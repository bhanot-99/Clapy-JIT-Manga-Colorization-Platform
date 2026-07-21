"""src/services/lora_trainer.py

Purpose: LoRATrainer — opt-in SDXL + PEFT LoRA fine-tune that teaches a
         Stable Diffusion XL UNet a single anime series' visual style from
         a handful of reference frames, producing a small ``.safetensors``
         adapter (a few MB) rather than a full model checkpoint — the
         "style math, not pixels" footprint described in CLAUDE.md.

         Mirrors the standard diffusers LoRA fine-tuning pattern (as in
         diffusers' own ``train_text_to_image_lora_sdxl.py`` example):
         freeze VAE + text encoders + base UNet weights, attach a PEFT
         LoRA adapter to the UNet's attention projections, and train only
         the adapter via the standard diffusion noise-prediction loss.

         Follows the project's "fail open" principle (CLAUDE.md invariant
         #4): a CUDA OOM during training retries once at half the batch
         size before raising ``GPUError`` — it never silently corrupts a
         partial LoRA.

PRD: F-1.10
Phase: P3.6 (opt-in)
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import structlog
import torch
from peft import LoraConfig  # type: ignore[attr-defined]  # peft has no py.typed __all__ export
from PIL import Image

from src.config.settings import get_settings
from src.utils.exceptions import GPUError, ValidationError

logger = structlog.get_logger()

_LORA_TARGET_MODULES = ["to_k", "to_q", "to_v", "to_out.0"]
_MIN_BATCH_SIZE = 1


@dataclass(frozen=True)
class LoRATrainingSample:
    """One (image, caption) training pair.

    Attributes:
        image:   A reference frame as a PIL Image (RGB).
        caption: Text prompt describing the frame, conventionally including
                 a per-anime trigger token, e.g. ``"a scene in the style of
                 <bluelock-style>"``.
    """

    image: Image.Image
    caption: str


@dataclass
class LoRATrainingConfig:
    """Hyperparameters for one LoRA training run.

    Attributes:
        rank:              LoRA adapter rank. Higher = more capacity, more VRAM.
        alpha:              LoRA scaling factor (conventionally 2x rank).
        learning_rate:      Optimizer learning rate.
        train_steps:        Number of optimizer steps to run.
        batch_size:         Samples per step. Halved automatically on OOM.
        mixed_precision:    ``"fp16"``, ``"bf16"``, or ``"no"``. Ignored on CPU.
        gradient_checkpointing: Trade compute for activation memory.
    """

    rank: int = 16
    alpha: int = 32
    learning_rate: float = 1e-4
    train_steps: int = 500
    batch_size: int = 1
    mixed_precision: str = "fp16"
    gradient_checkpointing: bool = True

    @classmethod
    def from_settings(cls) -> LoRATrainingConfig:
        """Build a config from the project's global settings.

        Returns:
            A :class:`LoRATrainingConfig` populated from ``settings.lora_*``.
        """
        s = get_settings()
        return cls(
            rank=s.lora_rank,
            alpha=s.lora_alpha,
            learning_rate=s.lora_learning_rate,
            train_steps=s.lora_train_steps,
            batch_size=s.lora_train_batch_size,
        )


@dataclass(frozen=True)
class LoRATrainingResult:
    """Outcome of a completed LoRA training run.

    Attributes:
        anime_id:         Identifier of the anime series trained on.
        output_path:      Path to the saved ``.safetensors`` LoRA weights.
        steps_completed:  Number of optimizer steps actually run.
        final_loss:       Loss value at the last completed step.
        device_used:      ``"cuda"`` or ``"cpu"``.
        batch_size_used:  Final batch size (may be lower than requested if
                          the OOM guard reduced it).
        duration_seconds: Wall-clock training duration.
    """

    anime_id: str
    output_path: str
    steps_completed: int
    final_loss: float
    device_used: str
    batch_size_used: int
    duration_seconds: float


class LoRATrainer:
    """Fine-tunes a per-anime LoRA adapter on top of a frozen SDXL UNet.

    Args:
        anime_id:    Identifier of the anime series (used in logs and the
                     output filename).
        model_name:  Base SDXL checkpoint to load. Defaults to
                     ``settings.sdxl_model_name``.
        config:      Training hyperparameters. Defaults to
                     :meth:`LoRATrainingConfig.from_settings`.
        pipeline:    Optional pre-constructed diffusers pipeline to train
                     against, injected in place of loading *model_name*.
                     Production code leaves this ``None``; tests pass a
                     small locally-constructed pipeline so a run can be
                     verified without downloading the ~7 GB SDXL checkpoint.

    Raises:
        ValidationError: If *anime_id* is empty.

    Example::

        trainer = LoRATrainer(anime_id="bluelock")
        result = trainer.train(samples)
        print(result.output_path)
    """

    def __init__(
        self,
        anime_id: str,
        model_name: str | None = None,
        config: LoRATrainingConfig | None = None,
        pipeline: Any | None = None,
    ) -> None:
        if not anime_id or not anime_id.strip():
            raise ValidationError("anime_id must not be empty")

        settings = get_settings()
        self._anime_id = anime_id
        self._model_name = model_name or settings.sdxl_model_name
        self._config = config or LoRATrainingConfig.from_settings()
        self._output_dir = Path(settings.lora_output_dir)
        self._injected_pipeline = pipeline
        self._device = self._select_device()

        logger.info(
            "lora_trainer_init",
            anime_id=anime_id,
            model_name=self._model_name,
            device=self._device,
            rank=self._config.rank,
            train_steps=self._config.train_steps,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def train(self, samples: list[LoRATrainingSample]) -> LoRATrainingResult:
        """Fine-tune a LoRA adapter on the given reference frames.

        Freezes the VAE, both text encoders, and the base UNet weights;
        trains only the PEFT LoRA adapter attached to the UNet's attention
        projections, using the standard diffusion noise-prediction loss.
        Retries once at half batch size on a CUDA OOM before raising.

        Args:
            samples: Reference (image, caption) pairs. Must be non-empty.

        Returns:
            A :class:`LoRATrainingResult` describing the completed run.

        Raises:
            ValidationError: If *samples* is empty.
            GPUError:        If training OOMs even at the minimum batch size.
        """
        if not samples:
            raise ValidationError("samples must not be empty")

        log = logger.bind(service="LoRATrainer", anime_id=self._anime_id)
        started_at = time.monotonic()

        pipeline = self._injected_pipeline or self._load_pipeline()
        self._attach_lora(pipeline)

        batch_size = min(self._config.batch_size, len(samples))
        try:
            steps_completed, final_loss = self._run_training_loop(pipeline, samples, batch_size)
        except torch.cuda.OutOfMemoryError as exc:
            log.warning("lora_train_oom_retry", batch_size=batch_size)
            torch.cuda.empty_cache()
            reduced_batch_size = max(_MIN_BATCH_SIZE, batch_size // 2)
            if reduced_batch_size >= batch_size:
                raise GPUError(
                    f"LoRA training OOM'd at the minimum batch size ({batch_size})",
                    detail={"anime_id": self._anime_id, "batch_size": batch_size},
                ) from exc
            try:
                steps_completed, final_loss = self._run_training_loop(
                    pipeline, samples, reduced_batch_size
                )
                batch_size = reduced_batch_size
            except torch.cuda.OutOfMemoryError as exc2:
                raise GPUError(
                    f"LoRA training OOM'd even at reduced batch size " f"({reduced_batch_size})",
                    detail={"anime_id": self._anime_id, "batch_size": reduced_batch_size},
                ) from exc2

        output_path = self._save(pipeline)
        duration = time.monotonic() - started_at

        log.info(
            "lora_train_completed",
            steps_completed=steps_completed,
            final_loss=round(final_loss, 6),
            device=self._device,
            batch_size=batch_size,
            duration_seconds=round(duration, 3),
        )

        return LoRATrainingResult(
            anime_id=self._anime_id,
            output_path=output_path,
            steps_completed=steps_completed,
            final_loss=final_loss,
            device_used=self._device,
            batch_size_used=batch_size,
            duration_seconds=round(duration, 3),
        )

    # ------------------------------------------------------------------
    # Private: setup
    # ------------------------------------------------------------------

    def _select_device(self) -> str:
        """Pick CUDA if available, else CPU, per the project's fail-open policy.

        Returns:
            ``"cuda"`` or ``"cpu"``.
        """
        if torch.cuda.is_available():
            return "cuda"
        logger.warning(
            "lora_trainer_cpu_fallback",
            anime_id=self._anime_id,
            reason="No CUDA device available; SDXL LoRA training on CPU is "
            "extremely slow and intended only for smoke-testing the pipeline, "
            "not production training runs.",
        )
        return "cpu"

    def _load_pipeline(self) -> Any:
        """Load the base SDXL pipeline, frozen for inference-mode weights.

        Returns:
            A ``diffusers.StableDiffusionXLPipeline`` instance with VAE and
            both text encoders in eval mode and ``requires_grad_(False)``.
        """
        from diffusers import StableDiffusionXLPipeline

        dtype = torch.float16 if self._device == "cuda" else torch.float32
        pipeline = StableDiffusionXLPipeline.from_pretrained(
            self._model_name,
            torch_dtype=dtype,
            use_safetensors=True,
        )
        pipeline = pipeline.to(self._device)

        pipeline.vae.requires_grad_(False)
        pipeline.text_encoder.requires_grad_(False)
        pipeline.text_encoder_2.requires_grad_(False)
        pipeline.unet.requires_grad_(False)

        if self._config.gradient_checkpointing:
            pipeline.unet.enable_gradient_checkpointing()

        return pipeline

    def _attach_lora(self, pipeline: Any) -> None:
        """Attach a PEFT LoRA adapter to the UNet's attention projections.

        Only the newly-added LoRA parameters end up with ``requires_grad=True``;
        every base weight stays frozen.

        Args:
            pipeline: The (possibly injected) SDXL pipeline to modify in place.
        """
        lora_config = LoraConfig(
            r=self._config.rank,
            lora_alpha=self._config.alpha,
            target_modules=_LORA_TARGET_MODULES,
            init_lora_weights="gaussian",  # type: ignore[arg-type]  # peft stub says bool, runtime also accepts "gaussian"
        )
        pipeline.unet.add_adapter(lora_config)

    # ------------------------------------------------------------------
    # Private: training loop
    # ------------------------------------------------------------------

    def _run_training_loop(
        self,
        pipeline: Any,
        samples: list[LoRATrainingSample],
        batch_size: int,
    ) -> tuple[int, float]:
        """Run the diffusion noise-prediction training loop.

        Args:
            pipeline:   The SDXL pipeline with a LoRA adapter attached.
            samples:    Reference (image, caption) pairs to train on.
            batch_size: Samples per optimizer step.

        Returns:
            ``(steps_completed, final_loss)``.

        Raises:
            torch.cuda.OutOfMemoryError: Propagated to the caller, which
                                          handles the batch-size-reduction retry.
        """
        trainable_params = [p for p in pipeline.unet.parameters() if p.requires_grad]
        optimizer = torch.optim.AdamW(trainable_params, lr=self._config.learning_rate)

        final_loss = 0.0
        for step in range(self._config.train_steps):
            batch = self._next_batch(samples, batch_size, step)
            loss = self._training_step(pipeline, batch)

            optimizer.zero_grad()
            loss.backward()  # type: ignore[no-untyped-call]  # torch.Tensor.backward has no stub signature
            optimizer.step()

            final_loss = float(loss.detach().item())
            if step % max(1, self._config.train_steps // 10) == 0:
                logger.debug(
                    "lora_train_step",
                    anime_id=self._anime_id,
                    step=step,
                    loss=round(final_loss, 6),
                )

        return self._config.train_steps, final_loss

    def _training_step(self, pipeline: Any, batch: list[LoRATrainingSample]) -> torch.Tensor:
        """Compute the diffusion noise-prediction loss for one batch.

        Encodes images to VAE latents, samples random noise and timesteps,
        forms the noisy latents per the scheduler's forward process, and
        returns the UNet's noise-prediction MSE loss.

        Args:
            pipeline: The SDXL pipeline with a LoRA adapter attached.
            batch:    Training samples for this step.

        Returns:
            A scalar loss tensor with a live autograd graph.
        """
        device = pipeline.unet.device
        dtype = pipeline.unet.dtype

        pixel_values = self._encode_images(pipeline, batch, device, dtype)
        with torch.no_grad():
            latents = pipeline.vae.encode(pixel_values).latent_dist.sample()
            latents = latents * pipeline.vae.config.scaling_factor

        noise = torch.randn_like(latents)
        timesteps = torch.randint(
            0,
            pipeline.scheduler.config.num_train_timesteps,
            (latents.shape[0],),
            device=device,
        ).long()
        noisy_latents = pipeline.scheduler.add_noise(latents, noise, timesteps)

        prompt_embeds, pooled_embeds = self._encode_prompts(pipeline, batch, device)
        add_time_ids = self._build_time_ids(pipeline, batch, device, dtype)

        model_pred = pipeline.unet(
            noisy_latents,
            timesteps,
            encoder_hidden_states=prompt_embeds,
            added_cond_kwargs={"text_embeds": pooled_embeds, "time_ids": add_time_ids},
        ).sample

        return torch.nn.functional.mse_loss(model_pred.float(), noise.float())

    def _encode_images(
        self,
        pipeline: Any,
        batch: list[LoRATrainingSample],
        device: torch.device,
        dtype: torch.dtype,
    ) -> torch.Tensor:
        """Convert a batch of PIL images into a normalised pixel tensor.

        Args:
            pipeline: The SDXL pipeline (used for its expected image size).
            batch:    Training samples for this step.
            device:   Target device for the tensor.
            dtype:    Target dtype for the tensor.

        Returns:
            A ``(B, 3, H, W)`` tensor in ``[-1, 1]``.
        """
        import numpy as np

        size = pipeline.unet.config.sample_size * pipeline.vae_scale_factor
        arrays = []
        for sample in batch:
            resized = sample.image.convert("RGB").resize((size, size))
            arr = np.asarray(resized, dtype=np.float32) / 127.5 - 1.0
            arrays.append(arr.transpose(2, 0, 1))

        tensor = torch.from_numpy(np.stack(arrays))
        return tensor.to(device=device, dtype=dtype)

    def _encode_prompts(
        self,
        pipeline: Any,
        batch: list[LoRATrainingSample],
        device: torch.device,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        """Encode captions with both SDXL text encoders.

        Args:
            pipeline: The SDXL pipeline.
            batch:    Training samples for this step.
            device:   Target device for the encoded tensors.

        Returns:
            ``(prompt_embeds, pooled_prompt_embeds)`` — the concatenated
            per-token hidden states and the pooled embedding SDXL expects.
        """
        captions = [sample.caption for sample in batch]
        with torch.no_grad():
            prompt_embeds, _, pooled_embeds, _ = pipeline.encode_prompt(
                prompt=captions,
                device=device,
                num_images_per_prompt=1,
                do_classifier_free_guidance=False,
            )
        return prompt_embeds, pooled_embeds

    def _build_time_ids(
        self,
        pipeline: Any,
        batch: list[LoRATrainingSample],
        device: torch.device,
        dtype: torch.dtype,
    ) -> torch.Tensor:
        """Build SDXL's ``add_time_ids`` conditioning tensor.

        SDXL's UNet additionally conditions on original image size, crop
        offset, and target size. For training on already-cropped reference
        frames, original size == target size and crop offset is zero.

        Args:
            pipeline: The SDXL pipeline (used for its configured sample size).
            batch:    Training samples for this step (only used for batch size).
            device:   Target device for the tensor.
            dtype:    Target dtype for the tensor.

        Returns:
            A ``(B, 6)`` tensor of time ids.
        """
        size = pipeline.unet.config.sample_size * pipeline.vae_scale_factor
        time_ids = torch.tensor([size, size, 0, 0, size, size], device=device, dtype=dtype)
        return time_ids.unsqueeze(0).repeat(len(batch), 1)

    @staticmethod
    def _next_batch(
        samples: list[LoRATrainingSample],
        batch_size: int,
        step: int,
    ) -> list[LoRATrainingSample]:
        """Deterministically cycle through *samples* in batch-sized windows.

        Args:
            samples:    Full training sample pool.
            batch_size: Samples per batch.
            step:       Current training step (used to advance the cycle).

        Returns:
            A list of length *batch_size*, wrapping around *samples* as needed.
        """
        n = len(samples)
        start = (step * batch_size) % n
        return [samples[(start + i) % n] for i in range(batch_size)]

    # ------------------------------------------------------------------
    # Private: persistence
    # ------------------------------------------------------------------

    def _save(self, pipeline: Any) -> str:
        """Save the trained LoRA adapter weights to disk.

        Args:
            pipeline: The SDXL pipeline with a trained LoRA adapter.

        Returns:
            Path to the written ``.safetensors`` file.
        """
        from diffusers.utils import convert_state_dict_to_diffusers
        from peft.utils import get_peft_model_state_dict  # type: ignore[attr-defined]

        self._output_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{self._anime_id}.safetensors"

        peft_state_dict = get_peft_model_state_dict(pipeline.unet)  # type: ignore[no-untyped-call]
        lora_state_dict = convert_state_dict_to_diffusers(peft_state_dict)
        type(pipeline).save_lora_weights(
            save_directory=str(self._output_dir),
            unet_lora_layers=lora_state_dict,
            weight_name=filename,
            safe_serialization=True,
        )

        output_path = str(self._output_dir / filename)
        logger.debug("lora_weights_saved", path=output_path)
        return output_path

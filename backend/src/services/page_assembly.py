"""src/services/page_assembly.py

Purpose: PageAssembler — reassembles a page's colorized panels back into
         one full-page image and applies an unsharp mask for clarity, per
         PRD F-2.9. Also restores each panel's original (uncolorized)
         pixels wherever TextProtector (P4.5) flagged a protected text
         region, so speech-bubble text stays crisp rather than being
         reproduced (imperfectly) by the diffusion model.

         A PageAssembler instance's :meth:`assemble` matches the
         InferencePipeline's ``PostProcessFn`` signature — it's the
         concrete implementation for the POST_PROCESSING seam P4.3 was
         built with.
PRD: F-2.9
Phase: P4.9
"""

from __future__ import annotations

from typing import Any

import cv2
import structlog
from numpy.typing import NDArray

from src.config.settings import get_settings
from src.services.inference_pipeline import InferenceContext, PanelState
from src.utils.exceptions import InferenceError, ValidationError

logger = structlog.get_logger()


class PageAssembler:
    """Composites colorized panels into a full page and sharpens the result.

    Args:
        unsharp_amount: Strength of the unsharp mask sharpening pass.
                        Defaults to ``settings.page_assembly_unsharp_amount``.
        unsharp_sigma:  Gaussian blur sigma used to build the unsharp mask.
                        Defaults to ``settings.page_assembly_unsharp_sigma``.

    Example::

        assembler = PageAssembler()
        page = assembler.assemble(context)  # context.state is COMPLETED-bound
    """

    def __init__(
        self,
        unsharp_amount: float | None = None,
        unsharp_sigma: float | None = None,
    ) -> None:
        settings = get_settings()
        self._unsharp_amount = (
            unsharp_amount if unsharp_amount is not None else settings.page_assembly_unsharp_amount
        )
        self._unsharp_sigma = (
            unsharp_sigma if unsharp_sigma is not None else settings.page_assembly_unsharp_sigma
        )
        self._log = logger.bind(service="PageAssembler")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def assemble(self, context: InferenceContext) -> NDArray[Any]:
        """Composite *context*'s colorized panels into one sharpened page.

        Args:
            context: An :class:`InferenceContext` whose panels have all
                      completed the INFERENCE stage (``colorized`` set).

        Returns:
            The full reassembled page, uint8 RGB, same shape as
            ``context.page_image``.

        Raises:
            ValidationError: If ``context.panels`` is empty.
            InferenceError:  If any panel is missing its ``colorized`` output
                             (INFERENCE hasn't actually run for it yet).
        """
        self._validate_context(context)
        canvas = context.page_image.copy()
        for panel_state in context.panels:
            if panel_state.colorized is None:
                raise InferenceError(
                    "PageAssembler requires every panel to have a colorized "
                    "output; INFERENCE has not completed for panel "
                    f"{panel_state.panel.panel_index}.",
                    detail={"panel_index": panel_state.panel.panel_index},
                )
            self._paste_panel(canvas, panel_state, context)

        sharpened = self._unsharp_mask(canvas)
        self._log.info("page_assembled", panel_count=len(context.panels))
        return sharpened

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _paste_panel(
        self,
        canvas: NDArray[Any],
        panel_state: PanelState,
        context: InferenceContext,
    ) -> None:
        """Paste one panel's (text-restored) colorized output onto *canvas*.

        Args:
            canvas:      The full-page array being assembled, mutated in place.
            panel_state: The panel's pipeline state (colorized output, text mask).
            context:     The page-level context, used to read the original crop.
        """
        panel = panel_state.panel
        colorized = panel_state.colorized
        assert colorized is not None  # checked by the caller

        target_h, target_w = panel.height, panel.width
        if colorized.shape[0] != target_h or colorized.shape[1] != target_w:
            colorized = cv2.resize(colorized, (target_w, target_h), interpolation=cv2.INTER_AREA)

        if panel_state.text_mask is not None and panel_state.text_mask.text_detected:
            original_crop = context.page_image[panel.y1 : panel.y2, panel.x1 : panel.x2]
            colorized = self._restore_text(colorized, original_crop, panel_state.text_mask.mask)

        canvas[panel.y1 : panel.y2, panel.x1 : panel.x2] = colorized

    @staticmethod
    def _restore_text(
        colorized: NDArray[Any],
        original: NDArray[Any],
        mask: NDArray[Any],
    ) -> NDArray[Any]:
        """Overwrite masked (text) pixels in *colorized* with *original*'s pixels.

        Args:
            colorized: The diffusion output for this panel.
            original:  The original B&W panel crop.
            mask:      Binary mask, non-zero where text was detected.

        Returns:
            A copy of *colorized* with text regions restored from *original*.
        """
        out = colorized.copy()
        text_pixels = mask.astype(bool)
        out[text_pixels] = original[text_pixels]
        return out

    def _unsharp_mask(self, image: NDArray[Any]) -> NDArray[Any]:
        """Apply an unsharp mask: ``sharpened = image + amount * (image - blurred)``.

        Args:
            image: uint8 RGB page array.

        Returns:
            A sharpened uint8 RGB array of the same shape.
        """
        blurred = cv2.GaussianBlur(image, (0, 0), self._unsharp_sigma)
        sharpened = cv2.addWeighted(
            image, 1.0 + self._unsharp_amount, blurred, -self._unsharp_amount, 0
        )
        return sharpened

    @staticmethod
    def _validate_context(context: InferenceContext) -> None:
        """Validate that *context* has at least one panel to assemble.

        Args:
            context: The context to validate.

        Raises:
            ValidationError: If ``context.panels`` is empty.
        """
        if not context.panels:
            raise ValidationError("context.panels is empty; nothing to assemble")

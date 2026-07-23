'use client';

import { AnimatePresence, motion } from 'framer-motion';
import { X } from 'lucide-react';
import { useEffect } from 'react';
import type { ReactNode } from 'react';

import { cn } from '@/lib/cn';
import { DURATION } from '@/lib/motion';

export interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  className?: string;
}

/**
 * Dialog primitive — design.md v4 §7.1. Bordered, `shadow-brut-lg`, sharp
 * corners. Modals stay `transform-origin: center` (emil-design-eng: unlike
 * popovers, they aren't anchored to a trigger) and enter from `scale(0.95)`,
 * never `scale(0)` — nothing in the real world appears from nothing.
 */
export function Modal({ open, onClose, title, children, className }: ModalProps) {
  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          {/* A scrim always dims, regardless of theme. */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: DURATION.base }}
            className="absolute inset-0 bg-black/50"
            onClick={onClose}
            aria-hidden
          />
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-labelledby="modal-title"
            initial={{ opacity: 0, scale: 0.95 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.95 }}
            transition={{ duration: DURATION.base, ease: [0.16, 1, 0.3, 1] }}
            style={{ transformOrigin: 'center' }}
            className={cn(
              'relative z-10 w-full max-w-md border-brut border-ink bg-paper p-6 shadow-brut-lg',
              className,
            )}
          >
            <div className="mb-4 flex items-center justify-between">
              <h2 id="modal-title" className="font-display text-2xl font-black uppercase">
                {title}
              </h2>
              <button
                onClick={onClose}
                aria-label="Close"
                className="flex h-8 w-8 items-center justify-center border-brut border-ink text-ink transition-colors hover:bg-ink hover:text-bone"
              >
                <X size={18} />
              </button>
            </div>
            {children}
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
}

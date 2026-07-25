import { fireEvent, render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { themeForIndex } from '@/components/shared/PanelArt';

import { SkeletonPage } from './SkeletonPage';

/**
 * Step C's client half: prefer the MangaDex @Home CDN URL, fall back to our own
 * proxy when that edge fails. @Home assignments are short-lived and individual
 * nodes do go bad, so the fallback is what makes it safe to skip our origin at
 * all.
 */
describe('SkeletonPage direct-CDN failover', () => {
  const PROXY = 'http://localhost:8000/manga/x/chapter/1/page/0/image?sig=abc';
  const DIRECT = 'https://uploads.mangadex.org/data-saver/hash/p0.jpg';
  const theme = themeForIndex(0);

  function renderPage(bwUrl: string | null, bwDirectUrl: string | null) {
    return render(
      <SkeletonPage
        bwUrl={bwUrl}
        bwDirectUrl={bwDirectUrl}
        theme={theme}
        opacity={1}
        showBadge
      />,
    );
  }

  it('prefers the direct CDN URL when one is available', () => {
    const { container } = renderPage(PROXY, DIRECT);

    expect(container.querySelector('img')).toHaveAttribute('src', DIRECT);
  });

  it('uses the proxy URL when no direct URL was supplied', () => {
    const { container } = renderPage(PROXY, null);

    expect(container.querySelector('img')).toHaveAttribute('src', PROXY);
  });

  it('falls back to the proxy after the direct URL errors', () => {
    const { container } = renderPage(PROXY, DIRECT);
    const img = container.querySelector('img');
    expect(img).not.toBeNull();

    fireEvent.error(img!);

    expect(container.querySelector('img')).toHaveAttribute('src', PROXY);
  });

  it('renders PanelArt instead of a broken img when neither URL exists', () => {
    const { container } = renderPage(null, null);

    expect(container.querySelector('img')).toBeNull();
  });
});

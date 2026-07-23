import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { LookaheadIndicator } from './LookaheadIndicator';

describe('LookaheadIndicator', () => {
  it('renders nothing when there is no next chapter', () => {
    const { container } = render(<LookaheadIndicator hasNextChapter={false} ready={false} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('shows the "ready" message once the next chapter is fully colorized', () => {
    render(<LookaheadIndicator hasNextChapter ready />);
    expect(screen.getByText(/already colorized & ready/i)).toBeInTheDocument();
  });

  it('shows the "colorizing" message while the next chapter is still in progress', () => {
    render(<LookaheadIndicator hasNextChapter ready={false} />);
    expect(screen.getByText(/colorizing in the background/i)).toBeInTheDocument();
  });
});

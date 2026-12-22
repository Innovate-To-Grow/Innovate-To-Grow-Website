import {cleanup, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it} from 'vitest';

import {ResponsiveBrandImage} from '@/components/ResponsiveBrandImage/ResponsiveBrandImage';

afterEach(cleanup);

describe('ResponsiveBrandImage', () => {
  it('renders the brand image with its intrinsic size, default alt and full-width sizes', () => {
    const {container} = render(<ResponsiveBrandImage brand="ucm" className="logo" loading="lazy" />);

    const img = screen.getByRole('img', {name: 'UC Merced'});
    expect(img).toHaveAttribute('src', '/assets/images/ucmlogo-230.webp');
    expect(img).toHaveAttribute('srcset', '/assets/images/ucmlogo-115.webp 115w, /assets/images/ucmlogo-230.webp 230w');
    expect(img).toHaveAttribute('width', '230');
    expect(img).toHaveAttribute('height', '57');
    expect(img).toHaveAttribute('sizes', '100vw');
    expect(img).toHaveAttribute('decoding', 'async');
    // Other <img> props pass through.
    expect(img).toHaveClass('logo');
    expect(img).toHaveAttribute('loading', 'lazy');

    const sources = container.querySelectorAll('source');
    expect(sources).toHaveLength(1);
    expect(sources[0]).toHaveAttribute('type', 'image/webp');
    expect(sources[0]).not.toHaveAttribute('media');
  });

  it('lets the caller override alt (including an empty decorative alt) and sizes', () => {
    const {rerender} = render(<ResponsiveBrandImage brand="i2g" alt="Home" sizes="64px" />);
    expect(screen.getByRole('img', {name: 'Home'})).toHaveAttribute('sizes', '64px');

    rerender(<ResponsiveBrandImage brand="i2g" alt="" />);
    expect(screen.queryByRole('img', {name: 'Innovate To Grow'})).not.toBeInTheDocument();
    expect(document.querySelector('img')).toHaveAttribute('alt', '');
  });

  it('puts the art-directed source first so it wins while its media query matches', () => {
    const {container} = render(
      <ResponsiveBrandImage
        brand="fullname"
        sizes="480px"
        artDirection={{media: '(max-width: 768px)', brand: 'i2g', sizes: '48px'}}
      />,
    );

    const [directed, fallback] = Array.from(container.querySelectorAll('source'));
    expect(directed).toHaveAttribute('media', '(max-width: 768px)');
    expect(directed).toHaveAttribute('srcset', '/assets/images/i2glogo-256.webp 256w, /assets/images/i2glogo-512.webp 512w');
    expect(directed).toHaveAttribute('sizes', '48px');
    expect(directed).toHaveAttribute('width', '512');
    expect(directed).toHaveAttribute('height', '512');
    expect(fallback).not.toHaveAttribute('media');
    expect(fallback).toHaveAttribute('sizes', '480px');
    expect(screen.getByRole('img', {name: 'Innovate To Grow'})).toHaveAttribute('width', '960');
  });

  it('gives the art-directed source the image sizes when it sets none', () => {
    const {container} = render(
      <ResponsiveBrandImage brand="fullname" sizes="320px" artDirection={{media: '(max-width: 480px)', brand: 'ucm'}} />,
    );

    expect(container.querySelector('source[media]')).toHaveAttribute('sizes', '320px');
  });
});

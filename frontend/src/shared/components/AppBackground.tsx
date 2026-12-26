import type { CSSProperties } from 'react';
import { useEffect, useState } from 'react';
import { usePreferences } from '../../stores';

type AppBackgroundProps = {
  className?: string;
};

const configuredImage = import.meta.env.VITE_APP_BACKGROUND_IMAGE?.trim();

function normalizeImageSource(value: string): string {
  const trimmed = value.trim();
  if (!trimmed) return '';
  if (/^[a-z][a-z\d+.-]*:/i.test(trimmed) || trimmed.startsWith('/')) return trimmed;
  if (/^[a-z]:[\\/]/i.test(trimmed)) {
    return `file:///${trimmed.replaceAll('\\', '/')}`;
  }
  return trimmed;
}

export function AppBackground({ className = '' }: AppBackgroundProps) {
  const backgroundImage = usePreferences((state) => state.backgroundImage);
  const backgroundBlur = usePreferences((state) => state.backgroundBlur);
  const backgroundOverlayStrength = usePreferences((state) => state.backgroundOverlayStrength);
  const rotationImages = usePreferences((state) => state.backgroundRotationImages);
  const advanceBackground = usePreferences((state) => state.advanceBackground);
  const rotationInterval = usePreferences((state) => state.backgroundRotationInterval);
  const [imageFailed, setImageFailed] = useState(false);
  const isLoginBackground = className.includes('login-background');

  useEffect(() => {
    if (isLoginBackground || rotationImages.length < 2) return;
    const timer = window.setInterval(advanceBackground, rotationInterval * 60_000);
    return () => window.clearInterval(timer);
  }, [isLoginBackground, rotationImages, rotationInterval, advanceBackground]);

  const image = normalizeImageSource(isLoginBackground
    ? '/backgrounds/default.png'
    : backgroundImage || configuredImage || '');
  useEffect(() => setImageFailed(false), [image]);
  const overlayStrength = Math.min(Math.max(backgroundOverlayStrength, 0), 80);

  // Login page: no blur, full brightness. Workspace: apply user settings
  const imageStyle = isLoginBackground
    ? { filter: 'blur(0px) brightness(100%)' }
    : { filter: `blur(${Math.min(Math.max(backgroundBlur, 0), 48)}px) brightness(100%)` };

  const overlayStyle = {
    opacity: overlayStrength / 100,
  } as CSSProperties;
  const displayedImage = imageFailed ? '' : image;
  const gradientStyle = displayedImage
    ? { opacity: 0.06 + (overlayStrength / 80) * 0.32 }
    : undefined;

  return (
    <div className={`app-background ${displayedImage ? 'has-image' : ''} ${className}`.trim()} aria-hidden="true">
      {displayedImage ? <img className="app-background-image" src={displayedImage} alt="" style={imageStyle} onError={() => setImageFailed(true)} /> : null}
      <div className="app-background-gradient" style={gradientStyle} />
      <div className="app-background-overlay" style={overlayStyle} />
    </div>
  );
}

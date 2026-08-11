import type { CSSProperties } from 'react';
import { useEffect, useMemo, useState } from 'react';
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
  const rotationEnabled = usePreferences((state) => state.backgroundRotationEnabled);
  const rotationInterval = usePreferences((state) => state.backgroundRotationInterval);
  const [rotationIndex, setRotationIndex] = useState(0);
  const [imageFailed, setImageFailed] = useState(false);
  const validRotationImages = useMemo(() => rotationImages.map(normalizeImageSource).filter(Boolean), [rotationImages]);

  const isLoginBackground = className.includes('login-background');

  useEffect(() => {
    setRotationIndex(0);
  }, [rotationEnabled, validRotationImages.length]);

  useEffect(() => {
    if (!rotationEnabled || validRotationImages.length < 2) return undefined;
    const timer = window.setInterval(() => {
      setRotationIndex((current) => (current + 1) % validRotationImages.length);
    }, Math.max(rotationInterval, 1) * 60 * 1000);
    return () => window.clearInterval(timer);
  }, [rotationEnabled, rotationInterval, validRotationImages.length]);

  const image = normalizeImageSource(
    rotationEnabled && validRotationImages.length > 0
      ? validRotationImages[rotationIndex % validRotationImages.length]
      : backgroundImage || configuredImage || '/backgrounds/default.png',
  );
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

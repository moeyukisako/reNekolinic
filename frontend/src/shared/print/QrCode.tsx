import { useEffect, useState } from 'react';
import QRCode from 'qrcode';

/** A document's identifier as a scannable code.
 *
 * Encoded locally rather than through an image service: a clinic's print station
 * may be offline, and an order's identifier should not be handed to a third party
 * to render. The data URL is generated once per value and rendered as an <img>, so
 * `waitForAssets` in PrintProvider waits for it like any other image.
 */
export function QrCode({ value, size = 96, className }: { value: string; size?: number; className?: string }) {
  const [dataUrl, setDataUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!value) {
      setDataUrl(null);
      return;
    }
    let active = true;
    QRCode.toDataURL(value, {
      width: size,
      margin: 0,
      // Pure black on white: thermal and laser printers both reproduce it cleanly,
      // and error correction M keeps the code readable on a smudged receipt.
      errorCorrectionLevel: 'M',
      color: { dark: '#000000ff', light: '#ffffffff' },
    })
      .then((url) => {
        if (active) setDataUrl(url);
      })
      .catch(() => {
        // A missing code must never stop a document from printing.
        if (active) setDataUrl(null);
      });
    return () => {
      active = false;
    };
  }, [value, size]);

  if (!dataUrl) return null;
  return <img className={className} src={dataUrl} alt="" width={size} height={size} />;
}

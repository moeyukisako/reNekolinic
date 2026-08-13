/** Paper geometry for printed documents.
 *
 * `@page size` cannot be set from a style attribute, so each paper gets a class
 * and a matching `@page` rule in print.css. The millimetre widths here drive the
 * on-screen preview, which scales the same markup down to fit a dialog.
 */

export type PaperName = 'A4' | 'A4_LANDSCAPE' | 'A5' | 'A5_LANDSCAPE' | 'RECEIPT_58' | 'RECEIPT_80';

/** `roll` is continuous thermal paper: one column, no page breaks, no margins. */
export type PaperVariant = 'sheet' | 'roll';

export type PaperSpec = {
  variant: PaperVariant;
  /** Printable width in millimetres, margins excluded. Drives preview scaling. */
  contentWidthMm: number;
  /** Fixed sheet height in millimetres; roll paper has none. */
  contentHeightMm: number | null;
};

export const PAPER_SPECS: Record<PaperName, PaperSpec> = {
  // A4 portrait, 12mm margins.
  A4: { variant: 'sheet', contentWidthMm: 186, contentHeightMm: 273 },
  A4_LANDSCAPE: { variant: 'sheet', contentWidthMm: 273, contentHeightMm: 186 },
  // A5 portrait, 12mm margins: 148 x 210mm less margins.
  A5: { variant: 'sheet', contentWidthMm: 124, contentHeightMm: 186 },
  A5_LANDSCAPE: { variant: 'sheet', contentWidthMm: 186, contentHeightMm: 124 },
  // Thermal rolls: nominal width less ~2mm of unprintable edge per side.
  RECEIPT_58: { variant: 'roll', contentWidthMm: 54, contentHeightMm: null },
  RECEIPT_80: { variant: 'roll', contentWidthMm: 76, contentHeightMm: null },
};

export const PAPER_CLASS: Record<PaperName, string> = {
  A4: 'paper-a4',
  A4_LANDSCAPE: 'paper-a4-landscape',
  A5: 'paper-a5',
  A5_LANDSCAPE: 'paper-a5-landscape',
  RECEIPT_58: 'paper-receipt-58',
  RECEIPT_80: 'paper-receipt-80',
};

export function paperSpec(paper: PaperName): PaperSpec {
  return PAPER_SPECS[paper];
}

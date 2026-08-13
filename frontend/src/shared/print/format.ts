/** Formatting for printed documents.
 *
 * `shared/format.ts` binds to `i18n.language`, the operator's UI language. Printed
 * documents follow the clinic's `document_language` instead, so these take the
 * locale explicitly rather than reading a global.
 */

export function printDate(value: string | null | undefined, locale: string): string {
  if (!value) return '';
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value));
}

export function printDateOnly(value: string | null | undefined, locale: string): string {
  if (!value) return '';
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium' }).format(new Date(value));
}

export function printMoney(value: number | string | null | undefined, locale: string): string {
  return new Intl.NumberFormat(locale, { style: 'currency', currency: 'CNY' }).format(Number(value || 0));
}

/** Plain number, for quantities and unit prices inside a dense table. */
export function printNumber(value: number | string | null | undefined, locale: string): string {
  return new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }).format(Number(value || 0));
}

/** A quantity with its unit, e.g. "2 tablet" or "30 片".
 *
 * The space is unconditional. Concatenating gave "2tablet" for Latin units while
 * CJK units happened to read cleanly, so the same receipt showed two formats; a
 * consistent separator is worth the slightly loose "30 片".
 */
export function quantityLabel(quantity: number | string | null | undefined, unit: string | null | undefined, locale: string): string {
  const amount = printNumber(quantity, locale);
  const suffix = (unit || '').trim();
  return suffix ? `${amount} ${suffix}` : amount;
}

/** Derive an age in years from a birth date, for the prescription's age field. */
export function ageFromBirthDate(birthDate: unknown): string {
  if (typeof birthDate !== 'string' || !birthDate.trim()) return '';
  const born = new Date(birthDate);
  if (Number.isNaN(born.getTime())) return '';
  const now = new Date();
  let age = now.getFullYear() - born.getFullYear();
  const monthDelta = now.getMonth() - born.getMonth();
  if (monthDelta < 0 || (monthDelta === 0 && now.getDate() < born.getDate())) age -= 1;
  return age >= 0 && age < 200 ? String(age) : '';
}

/** The patient's printable age.
 *
 * `age` is maintained by the API and is authoritative — it is recomputed from
 * `birth_date` on every write, so it cannot go stale while a birth date is on file.
 * The birth date and legacy metadata are only fallbacks for records written before
 * the column existed.
 */
export function printAge(patient: { age?: number | null; birth_date?: string | null; metadata?: Record<string, unknown> } | undefined): string {
  if (!patient) return '';
  if (typeof patient.age === 'number' && patient.age >= 0) return String(patient.age);
  return ageFromBirthDate(patient.birth_date ?? patient.metadata?.birth_date);
}

/** "通用名（商品名）" — the generic drug with its brand in parentheses.
 *
 * Regulations require the generic name on a prescription; the brand is what the
 * patient recognises on the box, so both are printed when they differ.
 */
export function drugLabel(item: {
  snapshot_name: string;
  generic_name?: string | null;
  product_name?: string | null;
}): string {
  const generic = (item.generic_name || '').trim();
  const brand = (item.product_name || '').trim();
  if (!generic) return brand || item.snapshot_name;
  return brand && brand !== generic ? `${generic}（${brand}）` : generic;
}

/** Dosage form and specification, e.g. "片剂 0.25g". */
export function drugSpecLabel(item: { dosage_form?: string | null; snapshot_specification?: string | null }): string {
  return [item.dosage_form, item.snapshot_specification].map((part) => (part || '').trim()).filter(Boolean).join(' ');
}

/** Most restrictive dispensing category across an order's drugs.
 *
 * A prescription is classified by the strictest drug it contains: one controlled
 * substance makes the whole sheet a controlled prescription, which changes how it
 * must be stored and for how long.
 */
const CATEGORY_RANK: Record<string, number> = {
  'OTC-GREEN': 0,
  'OTC-RED': 1,
  RX: 2,
  'RX-SPIRIT-2': 3,
  'RX-SPIRIT-1': 4,
};

export function strictestCategory(items: { dispensing_category?: string | null }[]): string | null {
  let best: string | null = null;
  for (const item of items) {
    const category = item.dispensing_category;
    if (!category || !(category in CATEGORY_RANK)) continue;
    if (best === null || CATEGORY_RANK[category] > CATEGORY_RANK[best]) best = category;
  }
  return best;
}

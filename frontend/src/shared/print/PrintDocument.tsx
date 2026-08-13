import { paperSpec } from './paper';
import type { DocumentProps } from './parts';
import { PrescriptionDocument } from './templates/PrescriptionDocument';
import { RetailReceiptDocument } from './templates/RetailReceiptDocument';
import { MedicalRecordDocument } from './templates/MedicalRecordDocument';

export type { DocumentProps } from './parts';

/** Dispatch a job to its template and apply the sheet-vs-roll frame class.
 *
 * Templates receive the resolved clinic profile and locale, so none of them read
 * global state — the same component renders identically on paper and in preview.
 */
export function PrintDocumentFrame({ job, profile, locale, copyNo }: DocumentProps) {
  const variant = paperSpec(job.paper).variant;
  const className = `print-doc ${variant === 'roll' ? 'is-roll' : 'is-sheet'}`;
  return (
    <div className={className} lang={locale}>
      {job.kind === 'PRESCRIPTION' ? <PrescriptionDocument job={job} profile={profile} locale={locale} copyNo={copyNo} /> : null}
      {job.kind === 'RETAIL_RECEIPT' ? <RetailReceiptDocument job={job} profile={profile} locale={locale} copyNo={copyNo} /> : null}
      {job.kind === 'MEDICAL_RECORD' ? <MedicalRecordDocument job={job} profile={profile} locale={locale} copyNo={copyNo} /> : null}
    </div>
  );
}

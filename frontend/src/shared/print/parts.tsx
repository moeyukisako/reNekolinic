import type { ClinicProfile, PrintJob } from './types';

export type DocumentProps<TJob extends PrintJob = PrintJob> = {
  job: TJob;
  profile: ClinicProfile;
  locale: string;
  /** 1 is the original; anything higher is a reprint and is marked as such. */
  copyNo: number | null;
};

/** Shared sheet header: clinic identity, document title, and reprint marker. */
export function SheetHeader({
  profile,
  title,
  copyNo,
  reprintLabel,
  showClinicName = true,
}: {
  profile: ClinicProfile;
  title: string;
  copyNo: number | null;
  reprintLabel: string;
  /** The prescription sheet prints the institution's name as its own banner above
   *  the header, so it asks the header not to repeat it. */
  showClinicName?: boolean;
}) {
  return (
    <>
      <div className="doc-header">
        <div className="doc-clinic">
          {profile.logo_path ? <img className="doc-logo" src={profile.logo_path} alt="" /> : null}
          <div>
            {showClinicName ? <div className="doc-clinic-name">{profile.clinic_name}</div> : null}
            <div className="doc-clinic-meta">
              {[profile.address, profile.phone].filter(Boolean).join(' · ')}
              {profile.license_no ? <div>{profile.license_no}</div> : null}
            </div>
          </div>
        </div>
        {copyNo !== null && copyNo > 1 ? <div className="doc-reprint">{reprintLabel}</div> : null}
      </div>
      <div className="doc-title">{title}</div>
    </>
  );
}

/** One label/value pair in the field grid under a sheet title. */
export function Field({
  label,
  value,
  span,
}: {
  label: string;
  value: React.ReactNode;
  span?: 'wide' | 'full';
}) {
  const spanClass = span === 'wide' ? ' doc-field-wide' : span === 'full' ? ' doc-field-full' : '';
  return (
    <div className={`doc-field${spanClass}`}>
      <span className="doc-field-label">{label}</span>
      <span className="doc-field-value">{value || ''}</span>
    </div>
  );
}

/** A signature line, printed with a name when the system recorded who acted.
 *
 * Prescribing and dispensing are recorded, so those lines print the operator's
 * name. Checking has no system record, so it is left blank to be signed by hand —
 * and so is an unfulfilled step, which must not appear pre-signed. */
export function SignatureLine({ label, value }: { label: string; value?: string | null }) {
  return (
    <div className="doc-signature">
      <span className="doc-field-label">{label}</span>
      {value ? <span className="doc-signature-name">{value}</span> : <span className="doc-signature-line" />}
    </div>
  );
}

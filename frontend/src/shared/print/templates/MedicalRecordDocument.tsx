import { useTranslation } from 'react-i18next';

import { printAge, printDate, printNumber } from '../format';
import { Field, SheetHeader, SignatureLine, type DocumentProps } from '../parts';
import type { MedicalRecordPrintJob } from '../types';

/** One free-text clinical block. Empty blocks are skipped so a short visit does
 *  not print a page of blank headings. */
function Block({ label, text }: { label: string; text?: string | null }) {
  if (!text || !text.trim()) return null;
  return (
    <div className="mr-block">
      <div className="mr-block-label">{label}</div>
      <div className="mr-block-text">{text}</div>
    </div>
  );
}

/** The medical record sheet, A4 portrait.
 *
 * Vitals are printed as a grid because they are read at a glance; histories and
 * advice are free text and keep their author's line breaks. Addenda print below
 * the record, each attributed and timestamped, since a correction may not
 * overwrite the original entry.
 */
export function MedicalRecordDocument({ job, profile, locale, copyNo }: DocumentProps<MedicalRecordPrintJob>) {
  const { t } = useTranslation();
  const translate = (key: string, options?: object) => t(key, { lng: locale, ...options }) as string;
  const { data, patient } = job;
  const genderLabel = translate(
    patient.gender === 'MALE' ? 'patients.genderMale' : patient.gender === 'FEMALE' ? 'patients.genderFemale' : 'patients.genderUnspecified',
  );
  const age = printAge(patient);
  const bloodPressure = data.systolic_bp && data.diastolic_bp ? `${data.systolic_bp}/${data.diastolic_bp} mmHg` : '';
  const diagnoses = data.diagnoses || [];

  return (
    <>
      <SheetHeader profile={profile} title={translate('print.medicalRecordTitle')} copyNo={copyNo} reprintLabel={translate('print.reprint', { copy: copyNo })} />

      <div className="doc-fields">
        <Field label={translate('print.fieldPatient')} value={patient.name} />
        <Field label={translate('print.fieldGender')} value={genderLabel} />
        <Field label={translate('print.fieldAge')} value={age} />
        <Field label={translate('print.fieldPhone')} value={patient.phone} />
        <Field label={translate('print.fieldDate')} value={printDate(data.created_at, locale)} span="wide" />
        <Field label={translate('print.fieldDoctor')} value={data.author_name} span="wide" />
      </div>

      <div className="doc-section">
        <div className="mr-vitals">
          <Field label={translate('patients.height')} value={data.height_cm ? `${printNumber(data.height_cm, locale)} cm` : ''} />
          <Field label={translate('patients.weight')} value={data.weight_kg ? `${printNumber(data.weight_kg, locale)} kg` : ''} />
          <Field label={translate('patients.temperature')} value={data.temperature_c ? `${printNumber(data.temperature_c, locale)} °C` : ''} />
          <Field label={translate('patients.pulse')} value={data.pulse ? String(data.pulse) : ''} />
          <Field label={translate('patients.bloodPressure')} value={bloodPressure} span="wide" />
          <Field label={translate('patients.allergy')} value={data.allergy_history || translate('patients.knownAllergy')} span="wide" />
        </div>
      </div>

      <Block label={translate('patients.chiefComplaint')} text={data.chief_complaint} />
      <Block label={translate('patients.currentHistory')} text={data.current_history} />
      <Block label={translate('patients.pastHistory')} text={data.past_history} />

      {diagnoses.length ? (
        <div className="mr-block">
          <div className="mr-block-label">{translate('patients.diagnoses')}</div>
          {diagnoses.map((diagnosis, index) => (
            <div className="mr-block-text" key={`${diagnosis.icd_code}-${index}`}>
              {index === 0 ? translate('patients.primaryDiagnosis') : translate('patients.secondaryDiagnosis')}: {diagnosis.icd_code} {diagnosis.disease_name}
              {diagnosis.description ? ` — ${diagnosis.description}` : ''}
            </div>
          ))}
        </div>
      ) : (
        <Block label={translate('patients.diagnosis')} text={data.diagnosis} />
      )}

      <Block label={translate('patients.medicalAdvice')} text={data.medical_advice} />

      {(data.addenda || []).map((addendum) => (
        <div className="mr-addendum" key={addendum.id}>
          <div className="mr-block-label">
            {translate('patients.addendumPrefix')} · {printDate(addendum.created_at, locale)}
            {addendum.author_name ? ` · ${addendum.author_name}` : ''}
          </div>
          <div className="mr-block-text">{addendum.content}</div>
        </div>
      ))}

      {/* The record's author is who wrote it, so the physician line prints their
          name rather than waiting for a signature. */}
      <div className="doc-footer">
        <SignatureLine label={translate('print.signatureDoctor')} value={data.author_name} />
        <div />
        <div />
      </div>
    </>
  );
}

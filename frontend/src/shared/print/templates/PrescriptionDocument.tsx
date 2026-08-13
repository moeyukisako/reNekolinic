import { useTranslation } from 'react-i18next';

import { drugLabel, drugSpecLabel, printAge, printDate, printMoney, quantityLabel, strictestCategory } from '../format';
import { Field, SheetHeader, SignatureLine, type DocumentProps } from '../parts';
import { QrCode } from '../QrCode';
import type { PrescriptionPrintGroup, PrescriptionPrintItem, PrescriptionPrintJob } from '../types';

/** Groups in clinical order, with any ungrouped legacy item in a trailing bucket.
 *
 * Prescriptions written before the group table existed have items but no groups,
 * and printing an old prescription must not silently drop its drugs.
 */
function sectionsOf(groups: PrescriptionPrintGroup[], items: PrescriptionPrintItem[]) {
  const grouped = [...groups].sort((left, right) => left.group_no - right.group_no);
  const claimed = new Set(grouped.flatMap((group) => group.items.map((item) => item.id)));
  const orphans = items.filter((item) => !claimed.has(item.id));
  return { grouped, orphans };
}

/** Solvent first, then additives: the order the nurse mixes the bottle in. */
const ROLE_ORDER: Record<string, number> = { SOLVENT: 0, SINGLE: 0, ADDITIVE: 1 };

function orderedItems(items: PrescriptionPrintItem[]): PrescriptionPrintItem[] {
  return [...items].sort((left, right) => (ROLE_ORDER[left.role || 'SINGLE'] ?? 1) - (ROLE_ORDER[right.role || 'SINGLE'] ?? 1));
}

/** "静脉滴注 · 每日一次 × 3天 · 60滴/分" — the group's administration orders.
 *
 * Directions only. The group's free-text note is printed on its own labelled line
 * rather than appended here: run together, a note reads as part of the dosage and
 * a dispenser cannot tell an instruction from a remark.
 *
 * Route and frequency labels are looked up in the document locale, not the
 * operator's UI language, so a zh-CN clinic prints Chinese for an English user.
 */
function usageLine(group: PrescriptionPrintGroup, t: (key: string, options?: object) => string): string {
  const parts: string[] = [];
  if (group.route) parts.push(t(`prescriptions.route.${group.route}`, { defaultValue: group.route }));
  const schedule = [
    group.frequency ? t(`prescriptions.frequency.${group.frequency}`, { defaultValue: group.frequency }) : '',
    group.days > 1 ? t('prescriptions.daysShort', { count: group.days }) : '',
  ]
    .filter(Boolean)
    .join(' × ');
  if (schedule) parts.push(schedule);
  if (group.drip_rate) parts.push(t('prescriptions.dripRateShort', { rate: group.drip_rate }));
  return parts.join(' · ');
}

/** The prescription sheet, A5 portrait by default.
 *
 * Layout follows the conventional Chinese prescription: clinic header with the
 * document's QR code and prescription class, the patient identity band and its
 * diagnosis, the drug list opened by an Rp marker and closed by an explicit end
 * marker, then the signature block pinned to the foot of the page. The end marker
 * matters — it is what stops a drug being added to a printed sheet by hand.
 */
export function PrescriptionDocument({ job, profile, locale, copyNo }: DocumentProps<PrescriptionPrintJob>) {
  const { t } = useTranslation();
  const translate = (key: string, options?: object) => t(key, { lng: locale, ...options }) as string;
  const { data, patient } = job;
  const { grouped, orphans } = sectionsOf(data.groups || [], data.items || []);
  const allItems = [...grouped.flatMap((group) => group.items), ...orphans];
  const genderLabel = patient
    ? translate(patient.gender === 'MALE' ? 'patients.genderMale' : patient.gender === 'FEMALE' ? 'patients.genderFemale' : 'patients.genderUnspecified')
    : '';
  const age = printAge(patient);
  const diagnoses = data.diagnoses || [];
  const category = strictestCategory(allItems);
  // Refund state is derived from the refund ledger, so it is shown alongside the
  // fulfilment status rather than replacing it.
  const refundState = data.refund_state && data.refund_state !== 'NONE' ? data.refund_state : null;

  const renderItem = (item: PrescriptionPrintItem, index: number) => {
    const spec = drugSpecLabel(item);
    return (
      <div className="rx-item" key={item.id}>
        <span className="rx-item-name">
          {index + 1}. {drugLabel(item)}
          {spec ? ` ${spec}` : ''}
        </span>
        <span className="rx-item-qty">× {quantityLabel(item.quantity_min_unit, item.min_unit, locale)}</span>
      </div>
    );
  };

  /** Per-drug directions: single dose, daily frequency, and route.
   *
   * The drug's own free-text usage is not folded in here — it is printed on its own
   * labelled line, so a remark can never be read as part of the dosage. */
  const itemDirections = (item: PrescriptionPrintItem, group: PrescriptionPrintGroup | null) => {
    const parts: string[] = [];
    if (item.dose_per_admin) {
      parts.push(translate('print.dosePerAdmin', { dose: quantityLabel(item.dose_per_admin, item.min_unit, locale) }));
    }
    if (group?.frequency) {
      parts.push(translate(`prescriptions.frequency.${group.frequency}`, { defaultValue: group.frequency }));
    }
    if (group?.route) {
      parts.push(translate(`prescriptions.route.${group.route}`, { defaultValue: group.route }));
    }
    return parts.join(' · ');
  };

  /** One drug: its numbered line, its directions, then its own note. */
  const renderLine = (item: PrescriptionPrintItem, index: number, group: PrescriptionPrintGroup | null) => {
    const directions = itemDirections(item, group);
    return (
      <div key={item.id}>
        {renderItem(item, index)}
        {directions ? <div className="rx-item-usage">{directions}</div> : null}
        {item.usage ? (
          <div className="rx-item-usage">
            <span className="rx-tag">{translate('print.fieldUsage')}</span> {item.usage}
          </div>
        ) : null}
      </div>
    );
  };

  return (
    <>
      {/* The institution's name stands alone above the sheet, centred and full
          width, because it names the issuing body rather than being one field of
          the header — a prescription is invalid without it. */}
      <div className="rx-institution">{profile.clinic_name}</div>

      <div className="rx-top">
        {/* The order's identifier, so a dispensing station can pull the record up
            without typing a UUID. */}
        <QrCode className="rx-qr" value={data.id} size={88} />
        <div className="rx-top-main">
          <SheetHeader profile={profile} title={translate('print.prescriptionTitle')} copyNo={copyNo} reprintLabel={translate('print.reprint', { copy: copyNo })} showClinicName={false} />
        </div>
        <div className="rx-top-marks">
          {category ? <div className="rx-category">{translate(`print.category.${category}`, { defaultValue: category })}</div> : null}
          <div className="rx-status">{translate(`status.${data.status}`, { defaultValue: data.status })}</div>
          {refundState ? <div className="rx-status is-refund">{translate(`print.refund.${refundState}`)}</div> : null}
        </div>
      </div>

      <div className="doc-fields">
        <Field label={translate('print.fieldNo')} value={data.prescription_no} span="wide" />
        <Field label={translate('print.fieldDate')} value={printDate(data.created_at, locale)} span="wide" />
        <Field label={translate('print.fieldPatient')} value={data.patient_name} />
        <Field label={translate('print.fieldGender')} value={genderLabel} />
        <Field label={translate('print.fieldAge')} value={age} />
        <Field label={translate('print.fieldPhone')} value={patient?.phone} />
        {diagnoses.length ? (
          <Field
            label={translate('print.fieldDiagnosis')}
            span="full"
            value={diagnoses
              .map(
                (diagnosis, index) =>
                  `${index === 0 ? translate('patients.primaryDiagnosis') : translate('patients.secondaryDiagnosis')}: ${diagnosis.icd_code} ${diagnosis.disease_name}`,
              )
              .join('； ')}
          />
        ) : null}
      </div>

      {/* Rp. is the conventional opening of the drug list. */}
      <div className="rx-rp">{translate('print.rpMarker')}</div>

      <div className="rx-groups">
        {grouped.map((group) => (
          <div className={`rx-group${group.group_type === 'INFUSION' ? ' is-infusion' : ''}`} key={group.id}>
            <div className="rx-group-head">
              {translate('prescriptions.groupNo', { no: group.group_no })}
              {group.group_type === 'INFUSION' ? ` · ${translate('prescriptions.groupTypeInfusion')}` : ''}
            </div>
            <div className="rx-group-items">{orderedItems(group.items).map((item, index) => renderLine(item, index, group))}</div>
            {usageLine(group, translate) ? (
              <div className="rx-group-usage">
                <span className="rx-tag">{translate('print.fieldUsage')}</span> {usageLine(group, translate)}
              </div>
            ) : null}
            {group.group_note ? (
              <div className="rx-group-note">
                <span className="rx-tag">{translate('print.fieldNote')}</span> {group.group_note}
              </div>
            ) : null}
          </div>
        ))}
        {orphans.length ? (
          <div className="rx-group">
            <div className="rx-group-items">{orphans.map((item, index) => renderLine(item, index, null))}</div>
          </div>
        ) : null}

        {/* Directions that apply to the whole order belong with the drug list, above
            the end marker: below it they would sit in the space the marker declares
            blank, and anything written there is by definition not part of the order. */}
        {data.usage_summary ? (
          <div className="rx-summary">
            <span className="rx-tag">{translate('print.fieldUsageSummary')}</span> {data.usage_summary}
          </div>
        ) : null}

        <div className="rx-end">{translate('print.listEnd')}</div>
      </div>

      {/* Pushed to the bottom of the sheet by `margin-top: auto`, so the signatures
          always sit at the foot of the page however short the drug list is. */}
      <div className="rx-foot">
        {/* Four blanks, because who the system says prescribed and who actually signed
            are different assertions: the printed name is a record, the signature is
            the physician's own attestation, and a sheet needs both. Dispensing and
            checking are the two pharmacy steps, signed by whoever performs them. */}
        <div className="doc-footer is-four">
          <SignatureLine label={translate('print.fieldDoctor')} value={data.doctor_name} />
          <SignatureLine label={translate('print.signatureDoctor')} />
          {/* Dispensing is recorded by the system, so a dispensed sheet prints the
              name; an undispensed one leaves the line blank to be signed by hand. */}
          <SignatureLine label={translate('print.signatureDispenser')} value={data.dispensed_by_name} />
          {/* Checking has no system record, so this line is always signed by hand. */}
          <SignatureLine label={translate('print.signatureChecker')} />
        </div>
        <div className="doc-note">
          {translate('print.prescriptionAmount', { amount: printMoney(data.total_amount, locale) })}
          {refundState ? ` · ${translate('print.refundedAmount', { amount: printMoney(data.refunded_amount || 0, locale) })}` : ''}
        </div>
      </div>
    </>
  );
}

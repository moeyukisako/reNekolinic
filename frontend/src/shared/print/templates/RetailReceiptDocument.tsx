import { useTranslation } from 'react-i18next';

import { drugLabel, drugSpecLabel, printDate, printMoney, quantityLabel } from '../format';
import type { DocumentProps } from '../parts';
import { QrCode } from '../QrCode';
import type { RetailReceiptPrintJob } from '../types';

/** Thermal receipt for a retail sale.
 *
 * Deliberately not a table: an 80mm roll has ~46 characters per line, so a drug
 * name and its money column are stacked instead of squeezed side by side. Amounts
 * are printed in figures only — the clinic does not require 中文金额大写.
 *
 * The foot carries the order's QR code and the two notices a retail pharmacy is
 * expected to display: the return policy, and the fact that a receipt is not an
 * invoice. Both are printed on every copy because a customer keeps the paper, not
 * the screen.
 */
export function RetailReceiptDocument({ job, profile, locale, copyNo }: DocumentProps<RetailReceiptPrintJob>) {
  const { t } = useTranslation();
  const translate = (key: string, options?: object) => t(key, { lng: locale, ...options }) as string;
  const { data } = job;
  // A retail order's drugs are never grouped, but read through the groups anyway
  // so a receipt reprinted for a grouped prescription still lists everything.
  const items = data.items?.length ? data.items : (data.groups || []).flatMap((group) => group.items);
  const refundState = data.refund_state && data.refund_state !== 'NONE' ? data.refund_state : null;
  // The sale is timed by its payment; an unpaid order falls back to when it was
  // raised, so the receipt always states a time.
  const transactedAt = data.paid_at || data.created_at;

  return (
    <>
      {/* Issuer and document type on separate lines. Interpolating the clinic into
          the title ran them together — "Nekolinic Test Clinic销售凭据" — and a Latin
          name against a CJK title has no word space to break at. */}
      <div className="rc-center rc-clinic-name">{profile.clinic_name}</div>
      <div className="rc-center rc-doc-title">{translate('print.receiptTitle')}</div>
      {profile.address || profile.phone ? (
        <div className="rc-center rc-meta">{[profile.address, profile.phone].filter(Boolean).join(' · ')}</div>
      ) : null}
      {profile.license_no ? <div className="rc-center rc-meta">{profile.license_no}</div> : null}
      {copyNo !== null && copyNo > 1 ? <div className="rc-center rc-meta">{translate('print.reprint', { copy: copyNo })}</div> : null}

      <div className="rc-rule" />

      <div className="rc-line">
        <span>{translate('print.fieldReceiptNo')}</span>
        <span>{data.prescription_no}</span>
      </div>
      <div className="rc-line">
        <span>{translate('print.fieldTransactedAt')}</span>
        <span>{printDate(transactedAt, locale)}</span>
      </div>
      {data.doctor_name ? (
        <div className="rc-line">
          <span>{translate('print.fieldOperator')}</span>
          <span>{data.doctor_name}</span>
        </div>
      ) : null}
      {data.payment_channel ? (
        <div className="rc-line">
          <span>{translate('print.fieldPaymentChannel')}</span>
          <span>{translate(`print.channel.${data.payment_channel}`, { defaultValue: data.payment_channel })}</span>
        </div>
      ) : null}

      <div className="rc-rule" />

      {/* Column headers over the item block. The detail line reads "数量 × 单价" then
          the extended amount, and without a header the customer has to infer which
          figure is which. */}
      <div className="rc-item-head">
        <span>{translate('print.receiptColumnItem')}</span>
        <span>{translate('print.receiptColumnAmount')}</span>
      </div>
      <div className="rc-item-head rc-item-head-detail">
        <span>{translate('print.receiptColumnQtyPrice')}</span>
      </div>

      {items.map((item) => {
        const spec = drugSpecLabel(item);
        return (
          <div className="rc-item" key={item.id}>
            <div className="rc-item-name">{drugLabel(item)}</div>
            {spec ? <div className="rc-item-spec">{spec}</div> : null}
            <div className="rc-item-detail">
              <span>
                {quantityLabel(item.quantity_min_unit, item.min_unit, locale)} × {printMoney(item.snapshot_unit_price, locale)}
              </span>
              <span>{printMoney(Number(item.snapshot_unit_price || 0) * item.quantity_min_unit, locale)}</span>
            </div>
          </div>
        );
      })}

      <div className="rc-rule" />

      <div className="rc-line rc-total">
        <span>{translate('print.receiptTotal')}</span>
        <span>{printMoney(data.total_amount, locale)}</span>
      </div>
      {refundState ? (
        <div className="rc-line rc-refund">
          <span>{translate(`print.refund.${refundState}`)}</span>
          <span>{printMoney(data.refunded_amount || 0, locale)}</span>
        </div>
      ) : null}

      <div className="rc-rule" />

      {/* Scannable order id, so a return can be looked up without rekeying it. */}
      <div className="rc-qr-block">
        <QrCode className="rc-qr" value={data.id} size={104} />
        <div className="rc-center rc-meta rc-order-id">{data.id}</div>
      </div>

      <div className="rc-policy">{translate('print.receiptReturnPolicy')}</div>
      <div className="rc-policy">{translate('print.receiptInvoiceNote')}</div>

      {profile.receipt_footer_note ? <div className="rc-footer">{profile.receipt_footer_note}</div> : null}
    </>
  );
}

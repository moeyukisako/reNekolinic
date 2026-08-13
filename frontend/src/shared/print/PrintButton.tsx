import { useEffect, useMemo, useRef, useState } from 'react';
import { Button, Modal, Select, Space, Typography } from 'antd';
import { useQuery } from '@tanstack/react-query';
import { Printer } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import { client } from '../../api/client';
import { endpoints } from '../../api/endpoints';
import { PAPER_CLASS, paperSpec, type PaperName } from './paper';
import { PrintDocumentFrame } from './PrintDocument';
import { FALLBACK_PROFILE } from './PrintProvider';
import { usePreviewScale, usePrint } from './PrintProvider';
import { DEFAULT_PAPER, documentIdOf, type PrintJob, type PrintRecordSummary } from './types';

const PAPER_LABEL_KEYS: Record<PaperName, string> = {
  A4: 'print.paperA4',
  A4_LANDSCAPE: 'print.paperA4Landscape',
  A5: 'print.paperA5',
  A5_LANDSCAPE: 'print.paperA5Landscape',
  RECEIPT_58: 'print.paperReceipt58',
  RECEIPT_80: 'print.paperReceipt80',
};

/** Papers offered for a job: the same family as its default.
 *
 * A prescription belongs on a sheet and a receipt on a roll; letting an operator
 * send a prescription to a 58mm thermal printer produces waste, not a document.
 */
function paperChoices(kind: PrintJob['kind']): PaperName[] {
  const variant = paperSpec(DEFAULT_PAPER[kind]).variant;
  return (Object.keys(PAPER_CLASS) as PaperName[]).filter((paper) => paperSpec(paper).variant === variant);
}

/** Print entry point: previews the document, then sends it to the printer.
 *
 * The preview renders the identical template at the identical paper width, only
 * scaled, so an operator who approves the preview gets that exact sheet. The
 * print-count summary is shown alongside, because a reprint carries a marker and
 * the operator should know before they commit.
 */
export function PrintButton({ job, disabled }: { job: PrintJob | null; disabled?: boolean }) {
  const { t } = useTranslation();
  const { print, printing, profile, locale } = usePrint();
  const [open, setOpen] = useState(false);
  const [paper, setPaper] = useState<PaperName>(job ? job.paper : 'A4');
  const stageRef = useRef<HTMLDivElement | null>(null);
  const [stageWidth, setStageWidth] = useState(0);
  const documentId = job ? documentIdOf(job) : '';

  const summary = useQuery<PrintRecordSummary>({
    queryKey: ['print-summary', job?.kind, documentId],
    queryFn: async () => (await client.get(endpoints.printing.printRecordSummary, { params: { document_kind: job?.kind, document_id: documentId } })).data,
    enabled: open && Boolean(job),
  });

  useEffect(() => {
    if (job) setPaper(job.paper);
  }, [job]);

  // The dialog width depends on the viewport, so the scale is measured rather
  // than assumed. ResizeObserver also covers the dialog's own open animation.
  useEffect(() => {
    const node = stageRef.current;
    if (!open || node === null) return;
    const observer = new ResizeObserver((entries) => setStageWidth(entries[0].contentRect.width));
    observer.observe(node);
    setStageWidth(node.clientWidth);
    return () => observer.disconnect();
  }, [open]);

  const scale = usePreviewScale(paper, stageWidth);
  const spec = paperSpec(paper);
  const previewJob = useMemo(() => (job ? { ...job, paper } : null), [job, paper]);
  const choices = job ? paperChoices(job.kind) : [];

  const send = async () => {
    if (previewJob === null) return;
    await print(previewJob);
    setOpen(false);
    void summary.refetch();
  };

  return (
    <>
      <Button icon={<Printer size={16} />} disabled={disabled || job === null} onClick={() => setOpen(true)}>
        {t('print.print')}
      </Button>
      <Modal
        title={t('print.preview')}
        open={open}
        width="min(960px, 96vw)"
        onCancel={() => setOpen(false)}
        footer={
          <Space>
            <Button onClick={() => setOpen(false)}>{t('print.close')}</Button>
            <Button type="primary" icon={<Printer size={16} />} loading={printing} onClick={() => void send()}>
              {t('print.print')}
            </Button>
          </Space>
        }
      >
        <Space className="print-preview-toolbar" wrap>
          <Select
            value={paper}
            onChange={setPaper}
            style={{ minWidth: 200 }}
            options={choices.map((option) => ({ value: option, label: t(PAPER_LABEL_KEYS[option]) }))}
          />
          <Typography.Text type="secondary">
            {summary.data && summary.data.copy_count > 0
              ? t('print.printedCount', { count: summary.data.copy_count })
              : t('print.notPrinted')}
          </Typography.Text>
        </Space>
        <div className="print-preview-stage" ref={stageRef}>
          {previewJob ? (
            <div
              className={`print-preview-page ${PAPER_CLASS[paper]}`}
              // `zoom` rather than `transform: scale()`: it reflows the box, so a
              // roll receipt of unknown height leaves no dead space beneath it.
              style={{
                zoom: scale,
                width: `${spec.contentWidthMm + 24}mm`,
                minHeight: spec.contentHeightMm ? `${spec.contentHeightMm + 24}mm` : undefined,
              }}
            >
              <PrintDocumentFrame job={previewJob} profile={profile ?? FALLBACK_PROFILE} locale={locale} copyNo={null} />
            </div>
          ) : null}
        </div>
      </Modal>
    </>
  );
}

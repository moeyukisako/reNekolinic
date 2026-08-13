import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useQuery } from '@tanstack/react-query';

import { client } from '../../api/client';
import { endpoints } from '../../api/endpoints';
import { useNotifications } from '../../stores';
import i18n from '../../i18n';
import { PAPER_CLASS, paperSpec, type PaperName } from './paper';
import type { ClinicProfile, PrintJob } from './types';
import { documentIdOf } from './types';
import { PrintDocumentFrame } from './PrintDocument';
import './print.css';

type PrintContextValue = {
  /** Render a document and open the browser print dialog. */
  print: (job: PrintJob) => Promise<void>;
  /** Mount a document into the on-screen preview without printing. */
  preview: (job: PrintJob) => void;
  closePreview: () => void;
  previewJob: PrintJob | null;
  profile: ClinicProfile | null;
  /** The clinic's document language, falling back to the UI language. */
  locale: string;
  printing: boolean;
};

const PrintContext = createContext<PrintContextValue | null>(null);

export const FALLBACK_PROFILE: ClinicProfile = {
  clinic_name: '',
  license_no: '',
  address: '',
  phone: '',
  logo_path: null,
  document_language: 'zh-CN',
  receipt_footer_note: '',
};

/** `@page` is document-global, so the active paper's size is injected per print. */
function pageRuleFor(paper: PaperName): string {
  const sizes: Record<PaperName, string> = {
    A4: 'A4 portrait',
    A4_LANDSCAPE: 'A4 landscape',
    A5: 'A5 portrait',
    A5_LANDSCAPE: 'A5 landscape',
    RECEIPT_58: '58mm auto',
    RECEIPT_80: '80mm auto',
  };
  const margin = paperSpec(paper).variant === 'roll' ? '0' : '12mm';
  return `@page { size: ${sizes[paper]}; margin: ${margin}; }`;
}

/** Resolve once the document's images have loaded, so nothing prints half-drawn. */
async function waitForAssets(root: HTMLElement): Promise<void> {
  const images = Array.from(root.querySelectorAll('img'));
  await Promise.all(
    images.map((image) =>
      image.complete
        ? Promise.resolve()
        : new Promise<void>((resolve) => {
            image.addEventListener('load', () => resolve(), { once: true });
            image.addEventListener('error', () => resolve(), { once: true });
          }),
    ),
  );
  if (document.fonts?.ready) {
    try {
      await document.fonts.ready;
    } catch {
      /* Font loading is best-effort; printing should not block on it. */
    }
  }
  // Let the browser lay the document out before measuring or printing it.
  await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
}

export function PrintProvider({ children }: { children: React.ReactNode }) {
  const [job, setJob] = useState<PrintJob | null>(null);
  const [previewJob, setPreviewJob] = useState<PrintJob | null>(null);
  const [printing, setPrinting] = useState(false);
  const [copyNo, setCopyNo] = useState<number | null>(null);
  const portalRef = useRef<HTMLElement | null>(null);
  const pushNotification = useNotifications((state) => state.push);

  // Every document header needs the clinic identity, so it is fetched once and
  // cached; it changes only when an administrator edits it in Settings.
  const { data: profile } = useQuery<ClinicProfile>({
    queryKey: ['clinic-profile'],
    queryFn: async () => (await client.get(endpoints.printing.clinicProfile)).data,
    staleTime: 5 * 60 * 1000,
    retry: 1,
    retryDelay: 1000,
  });

  if (portalRef.current === null && typeof document !== 'undefined') {
    let host = document.getElementById('print-root');
    if (host === null) {
      host = document.createElement('div');
      host.id = 'print-root';
      document.body.appendChild(host);
    }
    portalRef.current = host;
  }

  const activeProfile = profile ?? FALLBACK_PROFILE;
  const locale = activeProfile.document_language || i18n.language;

  const print = useCallback(
    async (nextJob: PrintJob) => {
      setPrinting(true);
      const styleTag = document.createElement('style');
      styleTag.id = 'print-page-rule';
      styleTag.textContent = pageRuleFor(nextJob.paper);
      document.head.appendChild(styleTag);
      try {
        // Record the print first: the copy number belongs on the sheet, and a
        // reprint must be visibly marked before it reaches the printer.
        let recordedCopy: number | null = null;
        try {
          const { data } = await client.post(endpoints.printing.printRecords, {
            document_kind: nextJob.kind,
            document_id: documentIdOf(nextJob),
            paper: nextJob.paper,
          });
          recordedCopy = data.copy_no;
        } catch {
          // Printing is a clinical necessity; a bookkeeping failure must not
          // block it. The sheet still prints, without a copy marker.
          pushNotification({
            title: i18n.t('print.recordFailed'),
            message: i18n.t('print.recordFailedDetail'),
            level: 'warning',
          });
        }
        setCopyNo(recordedCopy);
        setJob(nextJob);
        // Wait for the portal to commit before asking the browser to paint it.
        await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
        if (portalRef.current) await waitForAssets(portalRef.current);
        window.print();
      } finally {
        styleTag.remove();
        setJob(null);
        setCopyNo(null);
        setPrinting(false);
      }
    },
    [pushNotification],
  );

  const preview = useCallback((nextJob: PrintJob) => setPreviewJob(nextJob), []);
  const closePreview = useCallback(() => setPreviewJob(null), []);

  const value = useMemo<PrintContextValue>(
    () => ({ print, preview, closePreview, previewJob, profile: profile ?? null, locale, printing }),
    [print, preview, closePreview, previewJob, profile, locale, printing],
  );

  return (
    <PrintContext.Provider value={value}>
      {children}
      {job && portalRef.current
        ? createPortal(
            <div className={`print-sheet ${PAPER_CLASS[job.paper]}`}>
              <PrintDocumentFrame job={job} profile={activeProfile} locale={locale} copyNo={copyNo} />
            </div>,
            portalRef.current,
          )
        : null}
    </PrintContext.Provider>
  );
}

export function usePrint(): PrintContextValue {
  const context = useContext(PrintContext);
  if (context === null) throw new Error('usePrint must be used inside PrintProvider');
  return context;
}

/** Scale a full-size document down to fit the preview dialog's width. */
export function usePreviewScale(paper: PaperName, availableWidth: number): number {
  const spec = paperSpec(paper);
  // 1mm ≈ 3.7795px at 96dpi. Preview padding is 12mm per side (24mm total).
  const fullWidthPx = (spec.contentWidthMm + 24) * 3.7795;
  if (availableWidth <= 0 || fullWidthPx <= availableWidth) return 1;
  return Number((availableWidth / fullWidthPx).toFixed(3));
}

/** Keep the app's own scroll lock from clipping a print in progress. */
export function usePrintBodyGuard(): void {
  useEffect(() => {
    const before = () => document.body.classList.add('is-printing');
    const after = () => document.body.classList.remove('is-printing');
    window.addEventListener('beforeprint', before);
    window.addEventListener('afterprint', after);
    return () => {
      window.removeEventListener('beforeprint', before);
      window.removeEventListener('afterprint', after);
    };
  }, []);
}

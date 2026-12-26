import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { App, Button, Checkbox, Image, Modal, Popconfirm, Select, Switch, Tag, Typography, Upload } from 'antd';
import { Images, RotateCw, Upload as UploadIcon } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { endpoints } from '../../api/endpoints';
import { EmptyText } from '../../shared/components/EmptyText';
import { useSingleFlightMutation } from '../../shared/hooks/useSingleFlightMutation';
import { rotationMinutes, usePreferences } from '../../stores';

type BackgroundItem = { name: string; url: string };
type Gallery = { items: BackgroundItem[] };
type Draft = { images: string[]; rotate: boolean; minutes: number };
const galleryKey = ['background-gallery'];

export function BackgroundGallery({ canManage }: { canManage: boolean }) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const client = useQueryClient();
  const { backgroundImage, backgroundRotationImages, backgroundRotationInterval, applyBackgrounds } = usePreferences();
  const [draft, setDraft] = useState<Draft | null>(null);
  const gallery = useQuery({
    queryKey: galleryKey,
    queryFn: async () => (await api.get<Gallery>(endpoints.backgrounds)).data,
    enabled: !!draft,
    staleTime: 0,
  });
  const items = gallery.data?.items ?? [];
  const available = new Set(items.map(item => item.url));
  const selected = draft?.images.filter(url => available.has(url)) ?? [];
  const multiple = selected.length > 1;
  const rotating = backgroundRotationImages.length > 1;
  const stopping = rotating && multiple && !draft?.rotate;

  const upload = useSingleFlightMutation({
    mutationFn: async (file: File) => {
      const body = new FormData();
      body.append('file', file);
      return (await api.post<BackgroundItem>(endpoints.backgrounds, body)).data;
    },
    onSuccess: (item) => {
      applyBackgrounds([item.url]);
      client.setQueryData<Gallery>(galleryKey, data => data && ({ items: [item, ...data.items] }));
      void client.invalidateQueries({ queryKey: galleryKey });
      message.success(t('settings.backgroundUploaded'));
    },
    onError: () => message.error(t('settings.backgroundUploadFailed')),
  });

  const remove = useSingleFlightMutation({
    mutationFn: async (urls: string[]) => {
      const results = await Promise.allSettled(urls.map(url =>
        api.delete(endpoints.backgrounds + '/' + encodeURIComponent(url.split('/').pop()!))));
      return new Set(urls.filter((_, i) => results[i].status === 'fulfilled'));
    },
    onSuccess: (deleted, urls) => {
      if (deleted.size) {
        const remaining = items.filter(item => !deleted.has(item.url));
        client.setQueryData<Gallery>(galleryKey, { items: remaining });
        const saved = backgroundRotationImages.filter(url => !deleted.has(url) && available.has(url));
        if (saved.length !== backgroundRotationImages.length) {
          const fallback = remaining.find(item => item.url === '/backgrounds/default.png') ?? remaining[0];
          applyBackgrounds(saved.length || !fallback ? saved : [fallback.url]);
        }
        setDraft(null);
      }
      void client.invalidateQueries({ queryKey: galleryKey });
      if (deleted.size === urls.length) message.success(t('settings.backgroundDeleted'));
      else message.error(t('settings.backgroundDeleteFailed'));
    },
  });

  function save() {
    if (!draft || !selected.length || remove.isPending) return;
    if (stopping) {
      applyBackgrounds([available.has(backgroundImage) ? backgroundImage : selected[0]]);
    } else if (multiple && draft.rotate) {
      applyBackgrounds(selected, draft.minutes);
    } else if (!multiple) {
      applyBackgrounds(selected);
    } else return;
    setDraft(null);
    message.success(t('settings.backgroundApplied'));
  }

  return (
    <div className="background-image-controls">
      <Upload
        disabled={!canManage || upload.isPending}
        accept="image/*"
        showUploadList={false}
        beforeUpload={file => {
          upload.mutate(file);
          return false;
        }}
      >
        <Button disabled={!canManage || upload.isPending} icon={<UploadIcon size={15} />}>
          {t('settings.uploadBackground')}
        </Button>
      </Upload>
      <Button
        disabled={upload.isPending}
        icon={<Images size={15} />}
        onClick={() => setDraft({ images: backgroundRotationImages, rotate: rotating, minutes: backgroundRotationInterval })}
      >
        {t('settings.openBackgroundGallery')}
      </Button>
      <Typography.Text className="background-current-image" type="secondary">
        {backgroundImage ? t('settings.backgroundImageSelected') : t('settings.backgroundImageNone')}
      </Typography.Text>
      <Modal
        className="background-gallery-modal"
        title={t('settings.backgroundGallery')}
        open={!!draft}
        width={860}
        onCancel={() => { if (!remove.isPending) setDraft(null); }}
        onOk={save}
        okText={stopping ? t('settings.stopRotation') : multiple ? t('settings.saveRotation') : t('settings.applyBackground')}
        okButtonProps={{ disabled: !selected.length || (multiple && !draft?.rotate && !stopping) || remove.isPending }}
        footer={(_, { OkBtn, CancelBtn }) => draft && (
          <div className="background-gallery-footer">
            {canManage && (
              <Popconfirm
                title={t('settings.confirmBackgroundDelete', { count: selected.length })}
                onConfirm={() => remove.mutate(selected)}
                okButtonProps={{ danger: true }}
              >
                <Button danger disabled={!selected.length || remove.isPending}>
                  {t('settings.deleteSelectedBackgrounds')}
                </Button>
              </Popconfirm>
            )}
            <div className="background-gallery-footer-options">
              <span>{t('settings.backgroundRotation')}</span>
              <Switch
                aria-label={t('settings.backgroundRotation')}
                checked={multiple && draft.rotate}
                disabled={!multiple}
                checkedChildren={t('settings.enabled')}
                unCheckedChildren={t('settings.disabled')}
                onChange={rotate => setDraft({ ...draft, rotate })}
              />
              <Select
                size="small"
                aria-label={t('settings.backgroundRotationInterval')}
                value={draft.minutes}
                disabled={!multiple || !draft.rotate}
                options={rotationMinutes.map(value => ({ value, label: t('settings.minutes', { count: value }) }))}
                onChange={minutes => setDraft({ ...draft, minutes })}
              />
            </div>
            <span />
            <CancelBtn />
            <OkBtn />
          </div>
        )}
      >
        <div className="background-gallery-grid">
          {draft && items.map(item => (
            <div className={selected.includes(item.url) ? 'background-gallery-item selected' : 'background-gallery-item'} key={item.url}>
              <Checkbox
                aria-label={item.name}
                checked={selected.includes(item.url)}
                disabled={remove.isPending}
                onChange={event => {
                  const images = event.target.checked ? [...selected, item.url] : selected.filter(url => url !== item.url);
                  setDraft({ ...draft, images, rotate: images.length > 1 && draft.rotate });
                }}
              />
              {item.url === backgroundImage && <Tag color="success">{t('settings.backgroundInUse')}</Tag>}
              <Image preview src={item.url} alt={item.name} />
              <span title={item.name}>{item.name}</span>
            </div>
          ))}
        </div>
        {gallery.isError ? <Typography.Text type="danger">{t('common.loadFailed')}</Typography.Text>
          : gallery.isSuccess && !items.length && <EmptyText />}
        <div className="background-gallery-rotation">
          <RotateCw size={16} />
          <Typography.Text type="secondary">{t('settings.backgroundRotationSelectionHint')}</Typography.Text>
        </div>
      </Modal>
    </div>
  );
}

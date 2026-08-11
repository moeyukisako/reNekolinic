import { useQueryClient } from '@tanstack/react-query';
import { Col, Form, Input, InputNumber, Modal, Row, Select } from 'antd';
import { useTranslation } from 'react-i18next';
import { api } from '../../api';
import { useNotifications } from '../../stores';
import { useSingleFlightMutation as useMutation } from '../../shared/hooks/useSingleFlightMutation';

type DrugValues = {
  generic_name: string;
  product_name?: string;
  manufacturer_name: string;
  barcode?: string;
  pinyin_code?: string;
  dosage_form: string;
  package_unit: string;
  min_unit: string;
  package_size: number;
  specification: string;
  retail_price: number;
  dispensing_category: string;
  reimbursement_category: string;
  injection_role: string;
};

export function CreateDrugModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const [form] = Form.useForm<DrugValues>();
  const client = useQueryClient();
  const notify = useNotifications((state) => state.push);
  const create = useMutation({
    mutationFn: async (values: DrugValues) => (
      await api.post('/inventory/drugs', { ...values, approval_number: null })
    ).data,
    onSuccess: () => {
      notify({
        title: t('pharmacy.drugCreated'),
        message: t('pharmacy.drugCreatedDetail'),
        level: 'success',
      });
      void client.invalidateQueries({ queryKey: ['drugs'] });
      void client.invalidateQueries({ queryKey: ['inventory-overview'] });
      form.resetFields();
      onClose();
    },
    onError: () => notify({
      title: t('pharmacy.drugCreateFailed'),
      message: t('pharmacy.drugCreateFailedDetail'),
      level: 'error',
    }),
  });

  return (
    <Modal
      title={t('pharmacy.createDrugTitle')}
      width={760}
      open={open}
      onCancel={onClose}
      onOk={() => form.submit()}
      okButtonProps={{ disabled: create.isPending }}
    >
      <Form className="drug-create-form" form={form} layout="vertical" onFinish={(values) => create.mutate(values)}>
        <Row gutter={16}>
          <Col xs={24} md={12}>
            <Form.Item name="generic_name" label={t('pharmacy.genericName')} rules={[{ required: true }]}>
              <Input placeholder={t('pharmacy.genericNamePlaceholder')} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item name="product_name" label={t('pharmacy.productName')}>
              <Input placeholder={t('pharmacy.productNamePlaceholder')} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item name="manufacturer_name" label={t('pharmacy.manufacturer')} rules={[{ required: true }]}>
              <Input placeholder={t('pharmacy.manufacturerPlaceholder')} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item name="specification" label={t('pharmacy.specification')} rules={[{ required: true }]}>
              <Input placeholder={t('pharmacy.specificationPlaceholder')} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item name="retail_price" label={t('pharmacy.retailPrice')} rules={[{ required: true }]}>
              <InputNumber min={0} precision={4} placeholder={t('pharmacy.retailPricePlaceholder')} style={{ width: '100%' }} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item name="dosage_form" label={t('pharmacy.dosageForm')} rules={[{ required: true }]}>
              <Input placeholder={t('pharmacy.dosageFormPlaceholder')} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item name="dispensing_category" label={t('pharmacy.dispensingCategory', { defaultValue: 'Dispensing category' })} rules={[{ required: true }]} initialValue="OTC-GREEN">
              <Select options={['OTC-GREEN', 'OTC-RED', 'RX', 'RX-SPIRIT-1', 'RX-SPIRIT-2'].map((value) => ({ value, label: value }))} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item name="reimbursement_category" label={t('pharmacy.reimbursementCategory', { defaultValue: 'Reimbursement category' })} rules={[{ required: true }]} initialValue="CLASS_C">
              <Select options={[{ value: 'CLASS_A', label: t('pharmacy.classA', { defaultValue: 'Class A' }) }, { value: 'CLASS_B', label: t('pharmacy.classB', { defaultValue: 'Class B' }) }, { value: 'CLASS_C', label: t('pharmacy.classC', { defaultValue: 'Class C' }) }]} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            {/* Declared here so the prescription form can filter solvents and
                routes by data instead of guessing from the specification text. */}
            <Form.Item name="injection_role" label={t('pharmacy.injectionRole')} tooltip={t('pharmacy.injectionRoleHint')} rules={[{ required: true }]} initialValue="NONE">
              <Select options={[
                { value: 'NONE', label: t('pharmacy.injectionRoleNone') },
                { value: 'SOLVENT', label: t('pharmacy.injectionRoleSolvent') },
                { value: 'ADDITIVE', label: t('pharmacy.injectionRoleAdditive') },
              ]} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item name="barcode" label={t('pharmacy.barcode')}>
              <Input placeholder={t('pharmacy.barcodePlaceholder')} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item name="pinyin_code" label={t('pharmacy.pinyinCode')}>
              <Input placeholder={t('pharmacy.pinyinCodePlaceholder')} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item name="package_unit" label={t('pharmacy.packageUnit')} rules={[{ required: true }]}>
              <Input placeholder={t('pharmacy.packageUnitPlaceholder')} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item name="min_unit" label={t('pharmacy.minUnit')} rules={[{ required: true }]}>
              <Input placeholder={t('pharmacy.minUnitPlaceholder')} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item name="package_size" label={t('pharmacy.packageSize')} rules={[{ required: true }]}>
              <InputNumber
                min={1}
                placeholder={t('pharmacy.packageSizePlaceholder')}
                style={{ width: '100%' }}
              />
            </Form.Item>
          </Col>
        </Row>
      </Form>
    </Modal>
  );
}

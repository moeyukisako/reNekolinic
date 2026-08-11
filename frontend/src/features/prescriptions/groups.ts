import i18next from 'i18next';

export type PrescriptionGroupType = 'SINGLE' | 'INFUSION';
export type PrescriptionItemRole = 'SINGLE' | 'SOLVENT' | 'ADDITIVE';

export type GroupedItem = { id?: string; group_id?: string | null; role?: PrescriptionItemRole | null; snapshot_name: string; quantity_min_unit: number };
export type PrescriptionGroup = {
  id: string;
  group_no: number;
  group_type: PrescriptionGroupType;
  route?: string | null;
  frequency?: string | null;
  days: number;
  drip_rate?: number | null;
  group_note?: string | null;
};

/** Administrations per day. Mirrors FREQUENCY_PER_DAY in app/domain/prescriptions.py. */
export const FREQUENCY_PER_DAY: Record<string, number> = { QD: 1, BID: 2, TID: 3, QID: 4, Q12H: 2, Q8H: 3, Q6H: 4, QOD: 1, QN: 1, PRN: 1, STAT: 1 };

/** Parenteral routes. Only offered when the group's drug is actually injectable. */
export const INJECTION_ROUTE_CODES = ['IV_DRIP', 'IV_PUSH', 'IM'] as const;
/** Everything a non-injectable preparation can take. */
export const ENTERAL_ROUTE_CODES = ['PO', 'EXTERNAL', 'INHALE', 'OTHER'] as const;
export const ROUTE_CODES = [...INJECTION_ROUTE_CODES, ...ENTERAL_ROUTE_CODES] as const;
export const FREQUENCY_CODES = Object.keys(FREQUENCY_PER_DAY);

export type DrugInjectionRole = 'NONE' | 'SOLVENT' | 'ADDITIVE';

/**
 * Routes a group may use. An infusion group is parenteral by definition. A
 * single-drug group follows its drug: a non-injectable never offers injection
 * routes, and an injectable never offers oral or external ones. With no drug
 * picked yet the enteral set is shown, matching the default PO seed.
 */
export function routeOptionsFor(groupType: PrescriptionGroupType, injectionRole?: DrugInjectionRole | null): readonly string[] {
  if (groupType === 'INFUSION') return INJECTION_ROUTE_CODES;
  return injectionRole && injectionRole !== 'NONE' ? INJECTION_ROUTE_CODES : ENTERAL_ROUTE_CODES;
}

export function frequencyPerDay(frequency?: string | null): number {
  if (!frequency) return 1;
  return FREQUENCY_PER_DAY[frequency.trim().toUpperCase()] ?? 1;
}

export function expectedQuantity(dosePerAdmin?: number | null, frequency?: string | null, days?: number | null): number {
  if (!dosePerAdmin || dosePerAdmin <= 0) return 0;
  return dosePerAdmin * frequencyPerDay(frequency) * Math.max(Number(days) || 1, 1);
}

export function routeLabel(route?: string | null): string {
  if (!route) return '';
  return i18next.t(`prescriptions.route.${route}`, { defaultValue: route });
}

export function frequencyLabel(frequency?: string | null): string {
  if (!frequency) return '';
  return i18next.t(`prescriptions.frequency.${frequency}`, { defaultValue: frequency });
}

/** "第 1 组 · 静滴 · bid × 3天 · 60滴/分" — the clinical one-line header for a group. */
export function groupHeaderLabel(group: PrescriptionGroup): string {
  const parts = [i18next.t('prescriptions.groupNo', { no: group.group_no })];
  if (group.group_type === 'INFUSION') parts.push(i18next.t('prescriptions.groupTypeInfusion'));
  if (group.route) parts.push(routeLabel(group.route));
  const schedule = [frequencyLabel(group.frequency), group.days > 1 ? i18next.t('prescriptions.daysShort', { count: group.days }) : ''].filter(Boolean).join(' × ');
  if (schedule) parts.push(schedule);
  if (group.drip_rate) parts.push(i18next.t('prescriptions.dripRateShort', { rate: group.drip_rate }));
  return parts.filter(Boolean).join(' · ');
}

/** Attach items to their group, keeping ungrouped legacy/retail items in a trailing bucket. */
export function attachItems<T extends GroupedItem>(groups: PrescriptionGroup[], items: T[]): Array<{ group: PrescriptionGroup | null; items: T[] }> {
  const sections = groups.map((group) => ({ group, items: items.filter((item) => item.group_id === group.id) }));
  const ungrouped = items.filter((item) => !item.group_id);
  return ungrouped.length ? [...sections, { group: null, items: ungrouped }] : sections;
}

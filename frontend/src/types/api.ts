export type PageResponse<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

export type ApiError = {
  detail?: string;
  code?: string;
};

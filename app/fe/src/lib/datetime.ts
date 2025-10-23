const TIMEZONE_SUFFIX_REGEX = /([zZ]|[+-]\d{2}:\d{2})$/;

const ensureUtcSuffix = (value: string): string => {
  if (!value) {
    return value;
  }
  return TIMEZONE_SUFFIX_REGEX.test(value) ? value : `${value}Z`;
};

export const parseBackendTimestamp = (value: string): Date | null => {
  const normalized = ensureUtcSuffix(value);
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? null : date;
};

export const formatLocalTimestamp = (
  value: string,
  locale?: string | string[]
): string => {
  const date = parseBackendTimestamp(value);
  if (!date) {
    return value;
  }
  const day = `${date.getDate()}`.padStart(2, "0");
  const month = `${date.getMonth() + 1}`.padStart(2, "0");
  const year = date.getFullYear();
  const hours = `${date.getHours()}`.padStart(2, "0");
  const minutes = `${date.getMinutes()}`.padStart(2, "0");

  const datePart = `${day}/${month}/${year}`;

  if (locale) {
    try {
      const timePart = new Intl.DateTimeFormat(locale, {
        hour: "2-digit",
        minute: "2-digit",
      }).format(date);
      return `${datePart} ${timePart}`;
    } catch {
      // Fall through to manual formatting if Intl fails
    }
  }

  return `${datePart} ${hours}:${minutes}`;
};

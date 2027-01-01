export type User = {
  code: string; name: string; ring: string; team: string; bale_id?: string;
  is_coach: boolean; is_admin: boolean; is_ring_leader: boolean;
  is_workgroup_manager: boolean; is_concerned_member: boolean;
};
export type Attendance = { status: string; percent?: number | null; ring?: string; checked?: string; peers?: { name: string; percent: number | null }[] };
export type IndicatorAnswer = { id: string; label: string; type: string; value: string | number | boolean | null };
export type Indicator = { id: string; label: string; type: string; options: string[]; unit: string; required: boolean };
export type Growth = {
  day: string; dateJalali: string; sport: number; study?: number; reading: number; publish?: boolean;
  skillTitle?: string; learned?: string; practice?: string; responsibility?: string;
  leisure?: string; proof?: string; proofName?: string; userId?: string; userName?: string; ring?: string; group?: string;
  indicators?: IndicatorAnswer[];
};
export type Post = {
  id: string; authorId: string; name: string; title: string; text: string; type: string;
  coachPost: boolean; createdAt: string; avatar?: string; image?: string; video?: string; file?: string;
  fileName?: string; likes: number; recommends: number; liked: boolean; recommended: boolean; trending: boolean; bookmarked: boolean; comments: number;
  views: number; viewed: boolean;
  location?: string; ring?: string; group?: string; people?: string[];
};
export type Comment = {
  id: string; name: string; text: string; parent: string | null;
  likes: number; liked: boolean; createdAt: string;
};
export type Form = { id: string; title: string; team: string; questions: string[] };
export type LandingCard = {
  id: string; team: string; card_type: string; title: string; body: string;
  meeting_at: string | null; image: string | null; html_file: string | null;
  updated: string; author_name: string;
};
export type MemberTitle = {
  id: string; actor_code: string; actor_name: string; kind: string; team: string;
  week_start: string; wanted_poster: string | null; created: string;
};
export type ReportRole = { responsibility: string; group: string; label: string };
export type ReportColumn = { key: string; label: string };
export type ReportCard = { label: string; value: number; unit?: string };
export type ReportMember = { code: string; name: string; ring: string } & Record<string, string | number | null>;
export type ReportData = {
  responsibility: string; group: string; start: string; end: string;
  columns: ReportColumn[]; cards: ReportCard[]; members: ReportMember[];
};
export type AppState = {
  growth: Growth[]; stats: { posts: number; growth: number; followers: number; following: number };
  following: string[]; preferences: { avatar?: string; personalStatus?: { sportPlan: string; currentBook: string } };
  programPeople: {code: string; name: string; ring: string; team: string}[]; directory: User[]; messages: { id: string; text: string; name: string; date: string; seen: boolean }[];
  archive: { id: string; label: string; body: string; created: string }[];
  notifications: { kind: string; count: number }[];
  ringGrades: Record<string, number>; groupGrades: Record<string, number>;
  landing: { id: string; team: string; title: string; body: string }[];
  forms: Form[]; answers: { form_id: string; answers: string[] }[];
};
let csrf = '';

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (method !== 'GET') headers['X-CSRFToken'] = csrf;
  const isFile = body instanceof FormData;
  if (body && !isFile) headers['Content-Type'] = 'application/json';
  const response = await fetch('/api/' + path, {
    method, headers, credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.timeout(45000),
    body: body ? isFile ? body : JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({ detail: 'پاسخ سرور دریافت نشد.' }));
  if (!response.ok) {
    const message = typeof data.detail === 'string' ? data.detail : Object.values(data).flat().join(' ');
    throw new Error(message || 'درخواست انجام نشد. دوباره تلاش کنید.');
  }
  if (data.csrf) csrf = data.csrf;
  return data;
}
export async function upload(file: File | undefined, purpose: string) {
  if (!file?.size) return null;
  const limit = purpose === 'landing' ? 1 * 1024 * 1024 : 10 * 1024 * 1024;
  if (file.size > limit) throw new Error(purpose === 'landing' ? 'حداکثر حجم فایل ۱ مگابایت است.' : 'حداکثر حجم فایل ۱۰ مگابایت است.');
  const form = new FormData();
  form.append('file', file);
  return api<{ url: string; medium: string }>('files/upload/' + purpose + '/', 'POST', form);
}
const faFormatter = new Intl.NumberFormat('fa-IR');
export const fa = (value: number) => faFormatter.format(value);
export const dateLabel = (value: string) => new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? value + 'T12:00:00' : value).toLocaleDateString('fa-IR');
export function today() {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Tehran', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
}

// Jalali (Solar Hijri) ↔ Gregorian conversion
function div(a: number, b: number) { return Math.floor(a / b); }
export function gregorianToJalali(gy: number, gm: number, gd: number): [number, number, number] {
  const g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
  const gy2 = gm > 2 ? gy + 1 : gy;
  let days = 355666 + 365 * gy + div(gy2 + 3, 4) - div(gy2 + 99, 100) + div(gy2 + 399, 400) + gd + g_d_m[gm - 1];
  let jy = -1595 + 33 * div(days, 12053);
  days %= 12053;
  jy += 4 * div(days, 1461);
  days %= 1461;
  if (days > 365) { jy += div(days - 1, 365); days = (days - 1) % 365; }
  const jm = days < 186 ? 1 + div(days, 31) : 7 + div(days - 186, 30);
  const jd = 1 + (days < 186 ? days % 31 : (days - 186) % 30);
  return [jy, jm, jd];
}
export function jalaliToGregorian(jy: number, jm: number, jd: number): [number, number, number] {
  const sal_a = [0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  jy += 1595;
  let days = -355668 + 365 * jy + div(jy, 33) * 8 + div((jy % 33) + 3, 4) + jd + (jm < 7 ? (jm - 1) * 31 : (jm - 7) * 30 + 186);
  let gy = 400 * div(days, 146097);
  days %= 146097;
  if (days > 36524) { gy += 100 * div(--days, 36524); days %= 36524; if (days >= 365) days++; }
  gy += 4 * div(days, 1461); days %= 1461;
  if (days > 365) { gy += div(days - 1, 365); days = (days - 1) % 365; }
  let gd = days + 1;
  const leap = (gy % 4 === 0 && gy % 100 !== 0) || gy % 400 === 0;
  let gm = 1;
  for (; gm <= 12; gm++) {
    const v = sal_a[gm] + (gm === 2 && leap ? 1 : 0);
    if (gd <= v) break;
    gd -= v;
  }
  return [gy, gm, gd];
}
export function isoToJalali(iso: string): string {
  const d = new Date(iso + 'T12:00:00');
  const [jy, jm, jd] = gregorianToJalali(d.getFullYear(), d.getMonth() + 1, d.getDate());
  return `${jy}/${String(jm).padStart(2, '0')}/${String(jd).padStart(2, '0')}`;
}
export function jalaliToIso(jy: number, jm: number, jd: number): string {
  const [gy, gm, gd] = jalaliToGregorian(jy, jm, jd);
  return `${gy}-${String(gm).padStart(2, '0')}-${String(gd).padStart(2, '0')}`;
}
export const JALALI_MONTHS = ['فروردین', 'اردیبهشت', 'خرداد', 'تیر', 'مرداد', 'شهریور', 'مهر', 'آبان', 'آذر', 'دی', 'بهمن', 'اسفند'];
export function jalaliMonthLength(jy: number, jm: number): number {
  if (jm <= 6) return 31;
  if (jm <= 11) return 30;
  // Esfand has 30 days only in leap years. Asking the Gregorian converter whether
  // (jy, 12, 30) round-trips keeps this in sync with jalaliToGregorian.
  const [gy, gm, gd] = jalaliToGregorian(jy, 12, 30);
  const [ry, rm, rd] = gregorianToJalali(gy, gm, gd);
  return ry === jy && rm === 12 && rd === 30 ? 30 : 29;
}
export function jalaliToday(): [number, number, number] {
  const d = new Date();
  return gregorianToJalali(d.getFullYear(), d.getMonth() + 1, d.getDate());
}
export async function downloadReport(path: string, filename: string) {
  const response = await fetch('/api/' + path, { credentials: 'same-origin', cache: 'no-store' });
  if (!response.ok) {
    const data = await response.json().catch(() => ({ detail: '' }));
    throw new Error(data.detail || 'دریافت گزارش ممکن نشد. دوباره تلاش کنید.');
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url; link.download = filename; link.rel = 'noopener';
  document.body.appendChild(link); link.click(); link.remove();
  // Revoking synchronously can cancel the download in some browsers.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

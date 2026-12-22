/** @vitest-environment jsdom */
import React from 'react';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import { MemoryRouter } from 'react-router-dom';
import { ReportsPage } from './pages';
import { api, downloadReport } from './api';
import { useApp } from './context';

vi.mock('./context', () => ({ useApp: vi.fn() }));
vi.mock('./api', async importOriginal => ({
  ...await importOriginal<typeof import('./api')>(),
  api: vi.fn().mockResolvedValue({}), upload: vi.fn().mockResolvedValue(null),
  downloadReport: vi.fn().mockResolvedValue(undefined),
}));
beforeAll(() => {
  Object.defineProperty(window, 'matchMedia', { value: () => ({
    matches: true, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {},
  }) });
  vi.stubGlobal('IntersectionObserver', class { observe() {} unobserve() {} disconnect() {} });
});

const sportRole = { responsibility: 'sport', group: '27-114', label: 'تربیت بدنی' };
const reportData = {
  responsibility: 'sport', group: '27-114', start: '2026-01-03', end: '2026-01-09',
  cards: [{ label: 'اعضای گروه', value: 2 }, { label: 'مجموع ساعت ورزش', value: 3, unit: 'ساعت' }],
  columns: [{ key: 'active_days', label: 'روزهای فعال' }, { key: 'total_hours', label: 'مجموع ساعت ورزش' }],
  members: [
    { code: '27127', name: 'عضو الف', ring: '27-114', active_days: 2, total_hours: 3 },
    { code: '27128', name: 'عضو ب', ring: '27-114', active_days: 0, total_hours: null },
  ],
};

function context(reports: object[] = [sportRole]) {
  return {
    user: { code: 'u1', name: 'مسئول', ring: 'ستاد', team: '', is_admin: false, is_coach: false,
      is_ring_leader: false, is_workgroup_manager: false, is_concerned_member: false },
    attendance: null, reports, loading: false, error: '',
    data: { growth: [], stats: { posts: 0, growth: 0, followers: 0, following: 0 }, preferences: {},
      messages: [], directory: [], archive: [], notifications: [], forms: [], answers: [], following: [],
      ringGrades: {}, groupGrades: {}, landing: [], programPeople: [] },
    refresh: vi.fn().mockResolvedValue(undefined), restore: vi.fn().mockResolvedValue(undefined),
    logout: vi.fn().mockResolvedValue(undefined), toast: vi.fn(),
  };
}

const paths = () => vi.mocked(api).mock.calls.map(([path]) => String(path));
const reportsPaths = () => paths().filter(path => path.startsWith('reports/sport/?'));
const param = (path: string, key: string) => new URLSearchParams(path.split('?')[1]).get(key);
const daysBetween = (a: string, b: string) =>
  (new Date(a + 'T00:00:00').getTime() - new Date(b + 'T00:00:00').getTime()) / 86400000;

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(useApp).mockReturnValue(context() as ReturnType<typeof useApp>);
  vi.mocked(api).mockImplementation((async (path: string) => {
    if (String(path).startsWith('reports/')) return reportData;
    return {};
  }) as never);
});
afterEach(cleanup);

describe('role-based reports page', () => {
  it('fetches the assigned group and renders summary cards, columns and members', async () => {
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    expect(await screen.findByText('عضو الف')).toBeInTheDocument();
    expect(screen.getByText('عضو ب')).toBeInTheDocument();
    expect(screen.getByText('اعضای گروه')).toBeInTheDocument();
    expect(screen.getAllByText('مجموع ساعت ورزش').length).toBeGreaterThan(0);
    expect(screen.getByText('روزهای فعال')).toBeInTheDocument();
    const first = reportsPaths()[0];
    expect(param(first, 'group')).toBe('27-114');
    // A missing value is shown as an explicit dash rather than a fabricated zero.
    expect(screen.getByText('—')).toBeInTheDocument();
  });

  it('shows the no-access message when the account has no report role', () => {
    vi.mocked(useApp).mockReturnValue(context([]) as ReturnType<typeof useApp>);
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    expect(screen.getByText('دسترسی این صفحه برای حساب شما فعال نیست.')).toBeInTheDocument();
    expect(paths().some(path => path.startsWith('reports/'))).toBe(false);
  });

  it('shows a loading state while the report request is in flight', async () => {
    let release: () => void = () => {};
    vi.mocked(api).mockImplementation((async () => new Promise(resolve => {
      release = () => resolve(reportData);
    })) as never);
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    expect(await screen.findByText('در حال بارگذاری…')).toBeInTheDocument();
    release();
    await waitFor(() => expect(screen.queryByText('در حال بارگذاری…')).not.toBeInTheDocument());
  });

  it('shows an error state when the request fails', async () => {
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (String(path).startsWith('reports/')) throw new Error('دسترسی به گزارش این گروه برای حساب شما فعال نیست.');
      return {};
    }) as never);
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    expect(await screen.findByText('دسترسی به گزارش این گروه برای حساب شما فعال نیست.')).toBeInTheDocument();
  });

  it('refetches with the new start date when the calendar is changed', async () => {
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    await screen.findByText('عضو الف');
    fireEvent.change(screen.getByLabelText('از تاریخ'), { target: { value: '2026-01-01' } });
    await waitFor(() => expect(reportsPaths().some(path => param(path, 'start') === '2026-01-01')).toBe(true));
  });

  it('navigates to the previous week with the week buttons', async () => {
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    await screen.findByText('عضو الف');
    const initial = param(reportsPaths()[0], 'start')!;
    fireEvent.click(screen.getByRole('button', { name: 'هفتهٔ قبل' }));
    await waitFor(() => {
      const latest = param(reportsPaths().pop()!, 'start')!;
      expect(daysBetween(initial, latest)).toBe(7);
    });
  });

  it('disables forward navigation for the current week', async () => {
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    await screen.findByText('عضو الف');
    expect(screen.getByRole('button', { name: 'هفتهٔ بعد' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'هفتهٔ جاری' })).toBeEnabled();
  });

  it('filters the member table with the search box', async () => {
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    await screen.findByText('عضو الف');
    fireEvent.change(screen.getByLabelText('جست‌وجوی عضو'), { target: { value: 'عضو ب' } });
    expect(screen.queryByText('عضو الف')).not.toBeInTheDocument();
    expect(screen.getByText('عضو ب')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('جست‌وجوی عضو'), { target: { value: 'ناموجود' } });
    expect(screen.getByText('در این بازه یا برای این جست‌وجو عضوی یافت نشد.')).toBeInTheDocument();
  });

  it('downloads the Excel report for the selected range', async () => {
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    await screen.findByText('عضو الف');
    fireEvent.click(screen.getByRole('button', { name: 'دریافت اکسل' }));
    await waitFor(() => expect(downloadReport).toHaveBeenCalled());
    const [path, filename] = vi.mocked(downloadReport).mock.calls[0];
    expect(path).toContain('reports/sport/export/');
    expect(path).toContain('group=27-114');
    expect(filename).toMatch(/\.xlsx$/);
    expect(await screen.findByText('گزارش اکسل دانلود شد.')).toBeInTheDocument();
  });

  it('surfaces an error when the export fails', async () => {
    vi.mocked(downloadReport).mockRejectedValue(new Error('دریافت گزارش ممکن نشد. دوباره تلاش کنید.'));
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    await screen.findByText('عضو الف');
    fireEvent.click(screen.getByRole('button', { name: 'دریافت اکسل' }));
    expect(await screen.findByText('دریافت گزارش ممکن نشد. دوباره تلاش کنید.')).toBeInTheDocument();
  });
});

/** @vitest-environment jsdom */
import React from 'react';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import { MemoryRouter } from 'react-router-dom';
import { CoachPage, GrowthPage } from './pages';
import { api, today } from './api';
import { useApp } from './context';

vi.mock('./context', () => ({ useApp: vi.fn() }));
vi.mock('./api', async importOriginal => ({
  ...await importOriginal<typeof import('./api')>(),
  api: vi.fn().mockResolvedValue({}),
  upload: vi.fn().mockResolvedValue(null),
}));
beforeAll(() => {
  Object.defineProperty(window, 'matchMedia', { value: () => ({
    matches: true, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {},
  }) });
  vi.stubGlobal('IntersectionObserver', class { observe() {} unobserve() {} disconnect() {} });
  if (!HTMLDialogElement.prototype.showModal) {
    HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', ''); };
    HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) { this.removeAttribute('open'); };
  }
});

const member = {
  code: '90010', name: 'مربی تست', ring: '', team: '', is_admin: false, is_coach: true,
  is_ring_leader: false, is_workgroup_manager: false, is_concerned_member: false,
};
const people = [
  { code: '27127', name: 'عضو الف', ring: 'حلقه الف', team: 'آموزش', parameters: [], tracking_active: false, latest_submission: null, sync_status: null },
  { code: '27128', name: 'عضو ب', ring: 'حلقه الف', team: 'آموزش', parameters: ['study'], tracking_active: true, latest_submission: '2026-12-21', sync_status: 'synced' },
];
const choices = [
  { value: 'study', label: 'درس' }, { value: 'sport', label: 'ورزش' },
  { value: 'reading', label: 'مطالعه' }, { value: 'skill', label: 'مهارت' },
  { value: 'responsibility', label: 'مسئولیت‌پذیری' }, { value: 'leisure', label: 'اوقات فراغت' },
];

function context(user = member) {
  return {
    user, attendance: null, reports: [], loading: false, error: '',
    data: {
      growth: [], stats: { posts: 0, growth: 0, followers: 0, following: 0 }, preferences: {},
      messages: [], directory: people.map(person => ({
        ...person, is_coach: false, is_admin: false,
        is_ring_leader: false, is_workgroup_manager: false, is_concerned_member: false,
      })),
      archive: [], notifications: [], forms: [], answers: [], following: [],
      ringGrades: {}, groupGrades: {}, landing: [], programPeople: [],
    },
    refresh: vi.fn().mockResolvedValue(undefined), restore: vi.fn().mockResolvedValue(undefined),
    logout: vi.fn().mockResolvedValue(undefined), toast: vi.fn(),
  };
}

function listResponse(query = '') {
  const needle = query.toLowerCase();
  return {
    students: people.filter(person =>
      (person.name + person.code).toLowerCase().includes(needle)),
    parameters: choices,
    google_sheet_url: 'https://docs.google.com/spreadsheets/d/private-sheet-id-1234567890/edit',
  };
}

async function openTrackingTab() {
  fireEvent.click(screen.getByRole('button', { name: 'پیگیری افراد خاص' }));
  await screen.findByLabelText('جست‌وجوی اعضای مجاز');
  await waitFor(() => expect(screen.queryByText('در حال بارگذاری…')).not.toBeInTheDocument());
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(useApp).mockReturnValue(context() as ReturnType<typeof useApp>);
  vi.mocked(api).mockImplementation((async (path: string, method?: string) => {
    if (String(path).startsWith('oversight/')) return { rows: [], programs: [], reports: [] };
    if (String(path).startsWith('coach/tracking/students/?')) {
      const query = new URLSearchParams(String(path).split('?')[1]).get('search') || '';
      return listResponse(query);
    }
    if (String(path).startsWith('coach/tracking/students/') && (!method || method === 'GET')) {
      const code = String(path).split('/')[3];
      return { student: { code, name: people.find(person => person.code === code)?.name },
        parameters: [], active: false, choices };
    }
    if (String(path) === 'growth/tracking/') return { parameters: [] };
    return {};
  }) as never);
});
afterEach(cleanup);

describe('coach-specific growth tracking', () => {
  it('searches assigned students by name or identifier and renders the private report link', async () => {
    render(<MemoryRouter><CoachPage /></MemoryRouter>);
    await openTrackingTab();
    expect(await screen.findAllByText('عضو الف')).not.toHaveLength(0);
    const link = screen.getByRole('link', { name: 'مشاهده گزارش در Google Sheets' });
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
    fireEvent.change(screen.getByLabelText('جست‌وجوی اعضای مجاز'), { target: { value: '27128' } });
    await waitFor(() => expect(screen.queryByText('عضو الف')).not.toBeInTheDocument());
    expect(screen.getByText('عضو ب')).toBeInTheDocument();
    expect(vi.mocked(api).mock.calls.some(([path]) =>
      String(path).includes('search=27128'))).toBe(true);
  });

  it('allows selecting multiple students and removing one from the selection', async () => {
    render(<MemoryRouter><CoachPage /></MemoryRouter>);
    await openTrackingTab();
    const addButtons = await screen.findAllByRole('button', { name: 'افزودن به انتخاب' });
    fireEvent.click(addButtons[0]);
    fireEvent.click(addButtons[1]);
    expect(screen.getByText('اعضای انتخاب‌شده')).toBeInTheDocument();
    expect(screen.getAllByText('عضو الف').length).toBeGreaterThan(0);
    expect(screen.getAllByText('عضو ب').length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole('button', { name: 'حذف عضو الف از انتخاب' }));
    await waitFor(() => expect(
      screen.getAllByText('عضو الف').length
    ).toBe(1));
  });

  it('loads, edits, and saves an individual student configuration', async () => {
    render(<MemoryRouter><CoachPage /></MemoryRouter>);
    await openTrackingTab();
    fireEvent.click(screen.getAllByRole('button', { name: 'تنظیم شاخص‌ها' })[0]);
    const dialog = await screen.findByRole('dialog', { name: 'تنظیم پیگیری · عضو الف' });
    fireEvent.click(within(dialog).getByLabelText('درس'));
    fireEvent.click(within(dialog).getByLabelText('مهارت'));
    fireEvent.click(within(dialog).getByLabelText('پیگیری این عضو فعال باشد'));
    fireEvent.click(screen.getByRole('button', { name: 'ذخیرهٔ تنظیمات' }));
    await waitFor(() => expect(api).toHaveBeenCalledWith(
      'coach/tracking/students/27127/', 'PUT',
      { parameters: ['study', 'skill'], active: true },
    ));
  });

  it('saves an explicit disabled state', async () => {
    vi.mocked(api).mockImplementation((async (path: string, method?: string) => {
      if (String(path).startsWith('oversight/')) return { rows: [], programs: [], reports: [] };
      if (String(path).startsWith('coach/tracking/students/?')) return listResponse();
      if (String(path).startsWith('coach/tracking/students/') && (!method || method === 'GET')) {
        return { student: { code: '27127', name: 'عضو الف' },
          parameters: ['study'], active: true, choices };
      }
      return {};
    }) as never);
    render(<MemoryRouter><CoachPage /></MemoryRouter>);
    await openTrackingTab();
    fireEvent.click(screen.getAllByRole('button', { name: 'تنظیم شاخص‌ها' })[0]);
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByLabelText('پیگیری این عضو فعال باشد'));
    fireEvent.click(screen.getByRole('button', { name: 'ذخیرهٔ تنظیمات' }));
    await waitFor(() => expect(api).toHaveBeenCalledWith(
      'coach/tracking/students/27127/', 'PUT', { parameters: ['study'], active: false },
    ));
  });

  it('shows a clear empty state for a coach without student assignments', async () => {
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (String(path).startsWith('oversight/')) return { rows: [], programs: [], reports: [] };
      if (String(path).startsWith('coach/tracking/students/?')) {
        return { students: [], parameters: choices, google_sheet_url: null };
      }
      return {};
    }) as never);
    render(<MemoryRouter><CoachPage /></MemoryRouter>);
    await openTrackingTab();
    expect(await screen.findByText(/مدیر سایت باید دسترسی عضو را به شما اختصاص دهد/)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'مشاهده گزارش در Google Sheets' })).not.toBeInTheDocument();
  });

  it('highlights only coach-requested existing fields in the shared Daily Growth form', async () => {
    vi.mocked(useApp).mockReturnValue(context({ ...member, is_coach: false }) as ReturnType<typeof useApp>);
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === 'growth/tracking/') return { parameters: ['study', 'skill'] };
      return {};
    }) as never);
    render(<MemoryRouter><GrowthPage /></MemoryRouter>);
    await waitFor(() => expect(document.querySelectorAll('.coach-requested').length).toBe(2));
    expect(document.querySelectorAll('input[name="study"]').length).toBe(1);
    expect(screen.getAllByText('درخواست مربی').length).toBe(2);
    expect(screen.getByLabelText('ورزش')).toBeInTheDocument();
    expect(screen.getByLabelText('مطالعه')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'ثبت رشد امروز' })).toBeInTheDocument();
    expect(today()).toBeTruthy();
  });
});

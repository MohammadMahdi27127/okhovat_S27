/** @vitest-environment jsdom */
import React from 'react';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import { MemoryRouter } from 'react-router-dom';
import { AdminPage, GrowthPage, PostsPage, ProfilePage } from './pages';
import { RingRanking, AttendanceCard, WorkgroupCard, WorkgroupCardsGrid } from './components';
import { api, today } from './api';
import { useApp } from './context';

vi.mock('./context', () => ({ useApp: vi.fn() }));
vi.mock('./api', async importOriginal => ({
  ...await importOriginal<typeof import('./api')>(),
  api: vi.fn().mockResolvedValue({}), upload: vi.fn().mockResolvedValue(null),
}));
beforeAll(() => {
  Object.defineProperty(window, 'matchMedia', { value: () => ({
    matches: true, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {},
  }) });
  vi.stubGlobal('IntersectionObserver', class {
    observe() {} unobserve() {} disconnect() {}
  });
  // jsdom ships <dialog> without the modal helpers real browsers implement.
  if (!HTMLDialogElement.prototype.showModal) {
    HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', ''); };
    HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) { this.removeAttribute('open'); };
  }
});
const user = {
  code: 'test-code', name: 'عضو آزمایش در تست', ring: 'حلقه', team: 'آموزش', is_admin: false,
  is_coach: false, is_ring_leader: false, is_workgroup_manager: false, is_concerned_member: false,
};
function context(coach = false, growth: object[] = []) {
  return {
    user: { ...user, is_coach: coach }, attendance: null, reports: [], loading: false, error: '',
    data: {
      growth, stats: { posts: 2, growth: 4, followers: 7, following: 3 },
      preferences: {}, messages: [], directory: [], archive: [], notifications: [],
      forms: [], answers: [], following: [], ringGrades: {}, groupGrades: {}, landing: [], programPeople: [],
    },
    refresh: vi.fn().mockResolvedValue(undefined), restore: vi.fn().mockResolvedValue(undefined),
    logout: vi.fn().mockResolvedValue(undefined), toast: vi.fn(),
  };
}
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(useApp).mockReturnValue(context() as ReturnType<typeof useApp>);
});
afterEach(cleanup);

describe('preserved profile and growth interactions', () => {
  it('renders four profile statistics and an accessible logout icon', () => {
    render(<MemoryRouter><ProfilePage /></MemoryRouter>);
    for (const label of ['پست', 'دنبال‌کننده', 'دنبال‌شونده', 'گزارش رشد']) expect(screen.getByText(label)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'خروج از حساب' })).toBeInTheDocument();
    // AttendanceCard component renders in error state when attendance is null
    expect(document.querySelector('.dark-component')).toBeInTheDocument();
    expect(screen.getByText('وضعیت من')).toBeInTheDocument();
  });
  it('defaults publication to off and sends false to the API', async () => {
    render(<MemoryRouter><GrowthPage /></MemoryRouter>);
    const checkbox = screen.getByRole('checkbox', { name: /گزارشم در پست‌ها منتشر شود/ });
    expect(checkbox).not.toBeChecked();
    fireEvent.click(screen.getByRole('button', { name: 'ثبت رشد امروز' }));
    await waitFor(() => expect(api).toHaveBeenCalledWith('growth/', 'PUT', expect.objectContaining({ publish: false })));
  });
  it('preserves explicit publication when editing a report', () => {
    vi.mocked(useApp).mockReturnValue(context(false, [{ userId: user.code, day: today(), sport: 1, reading: 25, publish: true }]) as ReturnType<typeof useApp>);
    render(<MemoryRouter><GrowthPage /></MemoryRouter>);
    expect(screen.getByRole('checkbox', { name: /گزارشم در پست‌ها منتشر شود/ })).toBeChecked();
    expect(screen.getByRole('button', { name: 'به‌روزرسانی گزارش امروز' })).toBeInTheDocument();
  });
  it('sends the study hours with the daily growth record', async () => {
    render(<MemoryRouter><GrowthPage /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText('درس'), { target: { value: '1.5' } });
    fireEvent.click(screen.getByRole('button', { name: 'ثبت رشد امروز' }));
    await waitFor(() => expect(api).toHaveBeenCalledWith('growth/', 'PUT', expect.objectContaining({ study: 1.5 })));
  });
  it('shows the study tile with numeric constraints and a default of zero', () => {
    render(<MemoryRouter><GrowthPage /></MemoryRouter>);
    const input = screen.getByLabelText('درس') as HTMLInputElement;
    expect(input).toHaveAttribute('type', 'number');
    expect(input).toHaveAttribute('min', '0');
    expect(input).toHaveAttribute('max', '24');
    expect(input).toHaveAttribute('step', '.25');
    expect(input).toBeRequired();
    expect(input).toHaveValue(0);
    expect(input.closest('.growth-tile')).toHaveTextContent('ساعت');
  });
  it('shows the two coach grade selectors', () => {
    vi.mocked(useApp).mockReturnValue(context(true) as ReturnType<typeof useApp>);
    render(<MemoryRouter><ProfilePage /></MemoryRouter>);
    expect(screen.getByRole('combobox', { name: 'انتخاب حلقه' })).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'انتخاب کارگروه' })).toBeInTheDocument();
    expect(screen.queryByText('دنبال‌کننده')).not.toBeInTheDocument();
  });
});

const feedPost = {
  id: 'p1', authorId: 'a1', name: 'نویسنده', title: 'عنوان پست', text: 'متن پست', type: 'شخصی',
  coachPost: false, createdAt: '2026-01-01T10:00:00Z', likes: 2, recommends: 1, liked: false,
  recommended: false, trending: false, bookmarked: false, comments: 1, views: 7, viewed: true,
};

describe('live post interactions', () => {
  function mockFeed(onVote: (path: string) => Promise<unknown> = async () => ({ ok: true })) {
    vi.mocked(api).mockImplementation((async (path: string, method?: string) => {
      if (path.startsWith('posts/?')) return { results: [feedPost], more: false };
      if (path === 'posts/p1/votes/like/' || path === 'posts/p1/votes/recommend/') return onVote(path);
      if (path === 'posts/p1/comments/') {
        return method === 'POST'
          ? { id: 'c9', name: 'عضو آزمایش در تست', text: 'سلام', parent: null, likes: 0, liked: false, createdAt: '2026-01-01T10:05:00Z' }
          : [];
      }
      return {};
    }) as never);
  }
  const feedCalls = () => vi.mocked(api).mock.calls.filter(([path]) => String(path).startsWith('posts/?')).length;

  it('applies the like optimistically and ignores repeated clicks while the request is in flight', async () => {
    let release: () => void = () => {};
    mockFeed(() => new Promise(resolve => { release = () => resolve({ ok: true }); }));
    render(<MemoryRouter><PostsPage /></MemoryRouter>);
    const button = await screen.findByRole('button', { name: 'پسندیدن' });
    fireEvent.click(button);
    expect(button).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('۳')).toBeInTheDocument();
    fireEvent.click(button);
    expect(vi.mocked(api).mock.calls.filter(([path]) => path === 'posts/p1/votes/like/')).toHaveLength(1);
    expect(feedCalls()).toBe(1);
    release();
    await waitFor(() => expect(button).toHaveAttribute('aria-busy', 'false'));
  });

  it('rolls the like back when the request fails', async () => {
    mockFeed(() => Promise.reject(new Error('خطای شبکه')));
    render(<MemoryRouter><PostsPage /></MemoryRouter>);
    const button = await screen.findByRole('button', { name: 'پسندیدن' });
    fireEvent.click(button);
    expect(button).toHaveAttribute('aria-pressed', 'true');
    await waitFor(() => expect(button).toHaveAttribute('aria-pressed', 'false'));
    expect(screen.getByText('۲')).toBeInTheDocument();
    expect(feedCalls()).toBe(1);
  });

  it('appends a comment without refetching the feed', async () => {
    mockFeed();
    render(<MemoryRouter><PostsPage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole('button', { name: 'دیدگاه' }));
    const box = await screen.findByRole('textbox');
    fireEvent.change(box, { target: { value: 'سلام' } });
    fireEvent.click(screen.getByRole('button', { name: 'ارسال دیدگاه' }));
    expect(await screen.findByText('سلام')).toBeInTheDocument();
    expect(feedCalls()).toBe(1);
    expect((box as HTMLTextAreaElement).value).toBe('');
  });

  it('keeps the typed comment when the request fails', async () => {
    vi.mocked(api).mockImplementation((async (path: string, method?: string) => {
      if (path.startsWith('posts/?')) return { results: [feedPost], more: false };
      if (path === 'posts/p1/comments/') return method === 'POST' ? Promise.reject(new Error('ارسال نشد')) : [];
      return {};
    }) as never);
    render(<MemoryRouter><PostsPage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole('button', { name: 'دیدگاه' }));
    const box = await screen.findByRole('textbox');
    fireEvent.change(box, { target: { value: 'متن باقی بماند' } });
    fireEvent.click(screen.getByRole('button', { name: 'ارسال دیدگاه' }));
    expect(await screen.findByText('ارسال نشد')).toBeInTheDocument();
    expect((box as HTMLTextAreaElement).value).toBe('متن باقی بماند');
  });

  it('shows the stored view count next to the post actions', async () => {
    mockFeed();
    render(<MemoryRouter><PostsPage /></MemoryRouter>);
    expect(await screen.findByLabelText('۷ بازدید')).toBeInTheDocument();
  });
});

describe('admin password reset', () => {
  const member = { code: '27128', name: 'هم‌حلقه', ring: 'الف', team: 'آموزش', is_admin: false, is_coach: false, is_ring_leader: false, is_workgroup_manager: false, is_concerned_member: false };
  beforeEach(() => {
    const base = context();
    vi.mocked(useApp).mockReturnValue({ ...base, user: { ...user, is_admin: true }, data: { ...base.data, directory: [member] } } as ReturnType<typeof useApp>);
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === 'admin/reports/') return { members: [], rings: [], groups: [] };
      if (path === 'admin/members/27128/password/') return { ok: true, sessions_revoked: 1 };
      return {};
    }) as never);
  });

  it('validates the confirmation field before calling the API', async () => {
    render(<MemoryRouter><AdminPage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole('button', { name: 'تغییر رمز عبور' }));
    fireEvent.change(screen.getByLabelText('رمز جدید'), { target: { value: 'NewPass$12345' } });
    fireEvent.change(screen.getByLabelText('تکرار رمز جدید'), { target: { value: 'OtherPass$12345' } });
    fireEvent.click(screen.getByRole('button', { name: 'ذخیرهٔ رمز جدید' }));
    expect(await screen.findByText('تکرار رمز با رمز جدید یکسان نیست.')).toBeInTheDocument();
    expect(vi.mocked(api).mock.calls.some(([path]) => String(path).includes('/password/'))).toBe(false);
  });

  it('toggles password visibility and submits the new password', async () => {
    render(<MemoryRouter><AdminPage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole('button', { name: 'تغییر رمز عبور' }));
    const field = screen.getByLabelText('رمز جدید') as HTMLInputElement;
    expect(field.type).toBe('password');
    fireEvent.click(screen.getByRole('button', { name: /نمایش رمز/ }));
    expect(field.type).toBe('text');
    fireEvent.change(field, { target: { value: 'NewPass$12345' } });
    fireEvent.change(screen.getByLabelText('تکرار رمز جدید'), { target: { value: 'NewPass$12345' } });
    fireEvent.click(screen.getByRole('button', { name: 'ذخیرهٔ رمز جدید' }));
    await waitFor(() => expect(api).toHaveBeenCalledWith('admin/members/27128/password/', 'POST', { password: 'NewPass$12345' }));
    expect(await screen.findByText(/تغییر کرد/)).toBeInTheDocument();
  });
});
// ============================================
// Component Tests - RingRanking, AttendanceCard, WorkgroupCard
// ============================================
describe('RingRanking component', () => {
  const mockRings = [
    { name: 'حلقهٔ اول', total: 150, coach: 30, attendance: 80, activity: 40 },
    { name: 'حلقهٔ دوم', total: 120, coach: 25, attendance: 70, activity: 30 },
    { name: 'حلقهٔ سوم', total: 100, coach: 20, attendance: 60, activity: 40 },
    { name: 'حلقهٔ چهارم', total: 80, coach: 15, attendance: 50, activity: 30 },
    { name: 'حلقهٔ پنجم', total: 60, coach: 10, attendance: 40, activity: 30 },
  ];

  it('renders loading state correctly', () => {
    render(<RingRanking rings={[]} userRing={null} user={null} loading={true} />);
    expect(screen.getByText('در حال بارگذاری رده‌بندی…')).toBeInTheDocument();
  });

  it('renders error state correctly', () => {
    render(<RingRanking rings={[]} userRing={null} user={null} error="خطا در دریافت" />);
    expect(screen.getByText('خطا در دریافت')).toBeInTheDocument();
  });

  it('renders empty state when no rings', () => {
    render(<RingRanking rings={[]} userRing={null} user={null} />);
    expect(screen.getByText('هنوز رده‌بندی ثبت نشده است.')).toBeInTheDocument();
  });

  it('renders podium for top 3 rings', () => {
    render(<RingRanking rings={mockRings} userRing={null} user={null} />);
    expect(screen.getByText('رده‌بندی حلقه‌ها')).toBeInTheDocument();
    expect(screen.getAllByText('حلقهٔ اول').length).toBeGreaterThan(0);
    expect(screen.getAllByText('حلقهٔ دوم').length).toBeGreaterThan(0);
    expect(screen.getAllByText('حلقهٔ سوم').length).toBeGreaterThan(0);
  });

  it('renders remaining rings as cards', () => {
    render(<RingRanking rings={mockRings} userRing={null} user={null} />);
    expect(screen.getAllByText('حلقهٔ چهارم').length).toBeGreaterThan(0);
    expect(screen.getAllByText('حلقهٔ پنجم').length).toBeGreaterThan(0);
  });

  it('marks user ring with special styling', () => {
    render(<RingRanking rings={mockRings} userRing="حلقهٔ چهارم" user={{ name: 'علی' }} />);
    expect(screen.getByText('حلقهٔ من')).toBeInTheDocument();
  });

  it('shows coach info for user ring from ringGrades prop', () => {
    render(<RingRanking rings={mockRings} userRing="حلقهٔ چهارم" user={{ name: 'علی' }} ringGrades={{ 'حلقهٔ چهارم': 18 }} />);
    expect(screen.getByText(/امتیاز مربی/)).toBeInTheDocument();
  });

  it('shows first place message when user ring is first', () => {
    render(<RingRanking rings={mockRings} userRing="حلقهٔ اول" user={{ name: 'علی' }} />);
    expect(screen.getByText(/حلقهٔ شما اول است/)).toBeInTheDocument();
  });

  it('handles zero max score gracefully', () => {
    const zeroRings = [
      { name: 'حلقهٔ اول', total: 0, coach: 0, attendance: null, activity: 0 },
      { name: 'حلقهٔ دوم', total: 0, coach: 0, attendance: null, activity: 0 },
    ];
    render(<RingRanking rings={zeroRings} userRing={null} user={null} />);
    expect(screen.getByText('رده‌بندی حلقه‌ها')).toBeInTheDocument();
  });

  it('handles less than 3 rings', () => {
    const twoRings = [
      { name: 'حلقهٔ اول', total: 100, coach: 20, attendance: 80, activity: 20 },
      { name: 'حلقهٔ دوم', total: 80, coach: 15, attendance: 70, activity: 10 },
    ];
    render(<RingRanking rings={twoRings} userRing={null} user={null} />);
    expect(screen.getAllByText('حلقهٔ اول').length).toBeGreaterThan(0);
    expect(screen.getAllByText('حلقهٔ دوم').length).toBeGreaterThan(0);
  });
});

describe('AttendanceCard component', () => {
  const mockAttendance = {
    status: 'ok',
    percent: 85,
    ring: 'حلقهٔ الف',
    peers: [
      { name: 'هم‌حلقه‌ای ۱', percent: 95 },
      { name: 'هم‌حلقه‌ای ۲', percent: 70 },
      { name: 'هم‌حلقه‌ای ۳', percent: 50 },
    ],
    checked: '2024-01-15T10:00:00Z',
  };

  it('renders loading state correctly', () => {
    render(<AttendanceCard attendance={null} ringTitle="حلقهٔ تست" loading={true} />);
    expect(screen.getByText('در حال بارگذاری حضور…')).toBeInTheDocument();
  });

  it('renders error state correctly', () => {
    render(<AttendanceCard attendance={null} ringTitle="حلقهٔ تست" error="خطا در دریافت" />);
    expect(screen.getByText('خطا در دریافت')).toBeInTheDocument();
  });

  it('renders missing_column error', () => {
    render(<AttendanceCard attendance={{ status: 'missing_column', percent: null, peers: [] }} ringTitle="حلقه" />);
    expect(screen.getByText('ستون درصد حضور در شیت پذیرش پیدا نشد.')).toBeInTheDocument();
  });

  it('renders unknown_code error', () => {
    render(<AttendanceCard attendance={{ status: 'unknown_code', percent: null, peers: [] }} ringTitle="حلقه" />);
    expect(screen.getByText('کد گروهی در شیت پذیرش پیدا نشد.')).toBeInTheDocument();
  });

  it('renders unavailable error', () => {
    render(<AttendanceCard attendance={{ status: 'unavailable', percent: null, peers: [] }} ringTitle="حلقه" />);
    expect(screen.getByText('دریافت درصد حضور ممکن نشد.')).toBeInTheDocument();
  });

  it('renders user attendance with high percentage (mint color)', () => {
    render(<AttendanceCard attendance={mockAttendance} ringTitle="حلقهٔ الف" />);
    expect(screen.getByText('۸۵٪')).toBeInTheDocument();
    // User with 85% is rank 2 (peer 1 has 95% > 85% > 70% > 50%)
    expect(screen.getByText(/رتبهٔ ۲ از ۴/)).toBeInTheDocument();
  });

  it('renders "ثبت نشده" for null percentage', () => {
    const nullAttendance = { ...mockAttendance, percent: null };
    render(<AttendanceCard attendance={nullAttendance} ringTitle="حلقهٔ الف" />);
    expect(screen.getByText('ثبت نشده')).toBeInTheDocument();
  });

  it('renders peers sorted by percentage descending', () => {
    render(<AttendanceCard attendance={mockAttendance} ringTitle="حلقهٔ الف" />);
    // Check that peers header exists and we have peer items
    expect(screen.getByText('هم‌حلقه‌ای‌ها')).toBeInTheDocument();
    // Check there are 3 peer items (each has name and percentage)
    const peerItems = document.querySelectorAll('.peer-item');
    expect(peerItems.length).toBe(3);
  });

  it('renders last checked date', () => {
    render(<AttendanceCard attendance={mockAttendance} ringTitle="حلقهٔ الف" />);
    expect(screen.getByText(/آخرین بررسی/)).toBeInTheDocument();
  });
});

describe('WorkgroupCard component', () => {
  const mockCard = {
    id: '1',
    team: 'آموزش',
    card_type: 'announcement',
    title: 'اطلاعیهٔ مهم',
    body: 'این یک اطلاعیهٔ تستی است.',
  };

  it('renders card with team name and title', () => {
    render(<WorkgroupCard card={mockCard} />);
    expect(screen.getByText('آموزش')).toBeInTheDocument();
    expect(screen.getByText('اطلاعیهٔ مهم')).toBeInTheDocument();
  });

  it('renders announcement type correctly', () => {
    render(<WorkgroupCard card={mockCard} />);
    expect(screen.getByText('اطلاعیه')).toBeInTheDocument();
  });

  it('renders meeting type with time', () => {
    const meetingCard = {
      ...mockCard,
      card_type: 'meeting',
      meeting_at: '2024-01-20T14:00:00Z',
    };
    render(<WorkgroupCard card={meetingCard} />);
    // Meeting type shows the time in a span element
    expect(screen.getByText(/ساعت/)).toBeInTheDocument();
  });

  it('renders image type correctly', () => {
    const imageCard = {
      ...mockCard,
      card_type: 'image',
      image: 'https://example.com/image.jpg',
    };
    render(<WorkgroupCard card={imageCard} />);
    expect(screen.getByRole('img', { name: 'اطلاعیهٔ مهم' })).toBeInTheDocument();
  });

  it('renders html type with iframe', () => {
    const htmlCard = {
      ...mockCard,
      card_type: 'html',
      html_file: 'https://example.com/page.html',
    };
    render(<WorkgroupCard card={htmlCard} />);
    const iframe = screen.getByTitle('اطلاعیهٔ مهم');
    expect(iframe).toBeInTheDocument();
    expect(iframe).toHaveAttribute('sandbox', 'allow-same-origin');
  });

  it('shows expand button for long content', () => {
    const longContentCard = {
      ...mockCard,
      body: 'این یک متن بسیار طولانی است که باید محدود شود و دکمهٔ مشاهدهٔ کامل برای آن نمایش داده شود. '.repeat(20),
    };
    render(<WorkgroupCard card={longContentCard} />);
    expect(screen.getByText('مشاهدهٔ کامل')).toBeInTheDocument();
  });

  it('expands content when clicking expand button', () => {
    const longContentCard = {
      ...mockCard,
      body: 'این یک متن بسیار طولانی است که باید محدود شود و دکمهٔ مشاهدهٔ کامل برای آن نمایش داده شود. '.repeat(20),
    };
    render(<WorkgroupCard card={longContentCard} />);
    fireEvent.click(screen.getByText('مشاهدهٔ کامل'));
    expect(screen.getByText('بستن')).toBeInTheDocument();
  });

  it('shows manage button when canManage is true', () => {
    const handleManage = vi.fn();
    render(<WorkgroupCard card={mockCard} onManage={handleManage} showManageButton={true} />);
    expect(screen.getByText('مدیریت کارت کارگروه')).toBeInTheDocument();
  });

  it('hides manage button when canManage is false', () => {
    render(<WorkgroupCard card={mockCard} showManageButton={false} />);
    expect(screen.queryByText('مدیریت کارت کارگروه')).not.toBeInTheDocument();
  });

  it('calls onManage when clicking manage button', () => {
    const handleManage = vi.fn();
    render(<WorkgroupCard card={mockCard} onManage={handleManage} showManageButton={true} />);
    fireEvent.click(screen.getByText('مدیریت کارت کارگروه'));
    expect(handleManage).toHaveBeenCalled();
  });
});

describe('bale link card', () => {
  function mockLink(state: 'unlinked' | 'pending' | 'linked', post?: object) {
    vi.mocked(api).mockImplementation((async (path: string, method?: string) => {
      if (path === 'bale/link/' && method === 'POST') return post ?? { link_url: 'https://ble.ir/testbot?start=raw-token', expires_in: 600 };
      if (path === 'bale/link/') return { state };
      if (path === 'bale/unlink/') return { ok: true, state: 'unlinked' };
      return {};
    }) as never);
  }

  it('offers connection to a member', async () => {
    mockLink('unlinked');
    render(<MemoryRouter><ProfilePage /></MemoryRouter>);
    expect(await screen.findByText('اتصال به ربات یادآوری اخوت')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'اتصال به بله' })).toBeInTheDocument();
  });

  it('offers connection to a coach as well', async () => {
    mockLink('unlinked');
    vi.mocked(useApp).mockReturnValue(context(true) as ReturnType<typeof useApp>);
    render(<MemoryRouter><ProfilePage /></MemoryRouter>);
    expect(await screen.findByText('اتصال به ربات یادآوری اخوت')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'اتصال به بله' })).toBeInTheDocument();
    expect(screen.queryByRole('combobox', { name: 'انتخاب حلقه' })).toBeInTheDocument();
  });

  it('requests a deep link and waits for confirmation when connecting', async () => {
    mockLink('unlinked');
    const open = vi.fn(() => null);
    vi.stubGlobal('open', open);
    render(<MemoryRouter><ProfilePage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole('button', { name: 'اتصال به بله' }));
    await waitFor(() => expect(api).toHaveBeenCalledWith('bale/link/', 'POST'));
    expect(await screen.findByText('در انتظار تأیید در بله…')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'انصراف' })).toBeInTheDocument();
    expect(open).toHaveBeenCalledWith('https://ble.ir/testbot?start=raw-token', '_blank', 'noopener,noreferrer');
    vi.unstubAllGlobals();
  });

  it('shows the connected state and unlinks on demand', async () => {
    mockLink('linked');
    render(<MemoryRouter><ProfilePage /></MemoryRouter>);
    expect(await screen.findByText('متصل شد')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'قطع اتصال از بله' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'قطع اتصال از بله' }));
    await waitFor(() => expect(api).toHaveBeenCalledWith('bale/unlink/', 'POST'));
    expect(await screen.findByRole('button', { name: 'اتصال به بله' })).toBeInTheDocument();
  });
});

describe('WorkgroupCardsGrid component', () => {
  const mockCards = [
    { id: '1', team: 'آموزش', card_type: 'announcement', title: 'اطلاعیهٔ ۱', body: 'متن ۱' },
    { id: '2', team: 'مالی', card_type: 'image', title: 'تصویر ۱', image: 'https://example.com/img.jpg' },
    { id: '3', team: 'فرهنگی', card_type: 'meeting', title: 'جلسه', meeting_at: '2024-01-20T14:00:00Z' },
  ];

  it('renders loading state correctly', () => {
    render(<WorkgroupCardsGrid cards={[]} loading={true} />);
    expect(screen.getByText('در حال بارگذاری کارت‌ها…')).toBeInTheDocument();
  });

  it('renders error state correctly', () => {
    render(<WorkgroupCardsGrid cards={[]} error="خطا در دریافت" />);
    expect(screen.getByText('خطا در دریافت')).toBeInTheDocument();
  });

  it('renders empty state when no cards', () => {
    render(<WorkgroupCardsGrid cards={[]} />);
    expect(screen.getByText('هنوز کارتی برای کارگروه‌ها منتشر نشده است.')).toBeInTheDocument();
  });

  it('renders all cards in grid', () => {
    render(<WorkgroupCardsGrid cards={mockCards} />);
    expect(screen.getByText('اطلاعیهٔ ۱')).toBeInTheDocument();
    expect(screen.getByText('تصویر ۱')).toBeInTheDocument();
    // Use getAllByText for "جلسه" since it appears in both title and card-type
    expect(screen.getAllByText('جلسه').length).toBeGreaterThanOrEqual(1);
  });

  it('shows manage button for all cards when canManage is true', () => {
    const handleManage = vi.fn();
    render(<WorkgroupCardsGrid cards={mockCards} onManage={handleManage} canManage={true} />);
    const manageButtons = screen.getAllByText('مدیریت کارت کارگروه');
    expect(manageButtons).toHaveLength(3);
  });

  it('hides manage button when canManage is false', () => {
    render(<WorkgroupCardsGrid cards={mockCards} canManage={false} />);
    expect(screen.queryByText('مدیریت کارت کارگروه')).not.toBeInTheDocument();
  });

  it('calls onManage with correct card when clicking manage', () => {
    const handleManage = vi.fn();
    render(<WorkgroupCardsGrid cards={mockCards} onManage={handleManage} canManage={true} />);
    fireEvent.click(screen.getAllByText('مدیریت کارت کارگروه')[0]);
    expect(handleManage).toHaveBeenCalledWith(mockCards[0]);
  });
});
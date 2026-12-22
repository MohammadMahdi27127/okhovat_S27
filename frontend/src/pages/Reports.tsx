import { useEffect, useMemo, useState } from 'react';
import { api, dateLabel, downloadReport, fa, today, ReportData, ReportRole } from '../api';
import { useApp } from '../context';
import { Loading, Reveal, Title } from '../components';

const oneDay = 24 * 60 * 60 * 1000;

function iso(date: Date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}
function addDays(value: string, days: number) {
  const date = new Date(value + 'T00:00:00');
  return iso(new Date(date.getTime() + days * oneDay));
}
function weekStart(value: string) {
  const date = new Date(value + 'T00:00:00');
  return addDays(value, -((date.getDay() + 1) % 7));
}
const earlier = (a: string, b: string) => (a < b ? a : b);

export function ReportsPage() {
  const { reports } = useApp();
  const [selected, setSelected] = useState('');
  const [start, setStart] = useState(() => weekStart(today()));
  const [end, setEnd] = useState(() => today());
  const [data, setData] = useState<ReportData | null>(null);
  const [search, setSearch] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const todayIso = today();
  const role: ReportRole | null = reports.find(r => r.responsibility + '|' + r.group === selected) || reports[0] || null;

  useEffect(() => {
    if (!role) return;
    let active = true;
    setBusy(true); setError(''); setNotice('');
    api<ReportData>('reports/' + role.responsibility + '/?' + new URLSearchParams({ group: role.group, start, end }))
      .then(result => { if (active) setData(result); })
      .catch(e => { if (active) { setError(e.message); setData(null); } })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [role, start, end]);

  const members = useMemo(() => {
    const rows = data?.members || [];
    if (!search.trim()) return rows;
    const needle = search.trim();
    return rows.filter(row => (row.name + ' ' + row.code).includes(needle));
  }, [data, search]);

  function shiftWeek(delta: number) {
    const next = addDays(weekStart(start), delta * 7);
    if (next > todayIso) return;
    setStart(next);
    setEnd(earlier(addDays(next, 6), todayIso));
  }
  function thisWeek() {
    setStart(weekStart(todayIso));
    setEnd(todayIso);
  }
  async function exportReport() {
    if (!role) return;
    setError(''); setNotice('');
    try {
      await downloadReport('reports/' + role.responsibility + '/export/?' + new URLSearchParams({ group: role.group, start, end }),
        `report-${role.responsibility}-${start}-${end}.xlsx`);
      setNotice('گزارش اکسل دانلود شد.');
    } catch (e) { setError((e as Error).message); }
  }

  if (!reports.length) {
    return <><Title title="گزارش‌ها" subtitle="گزارش‌های گروهی بر اساس مسئولیت" />
      <div className="card">دسترسی این صفحه برای حساب شما فعال نیست.</div></>;
  }

  return <>
    <Title title="گزارش‌ها" subtitle="گزارش گروهی بر اساس مسئولیت و بازهٔ زمانی" />
    {reports.length > 1 && <div className="tabs">{reports.map(item =>
      <button key={item.responsibility + item.group} className={'tab ' + (item === role ? 'active' : '')}
        onClick={() => setSelected(item.responsibility + '|' + item.group)}>{item.label}</button>)}</div>}
    <Reveal className="card">
      <div className="sectionhead"><h2>{role!.label} · گروه {role!.group}</h2></div>
      <div className="row">
        <label className="field">از تاریخ<input type="date" value={start} max={end} onChange={e => setStart(e.target.value)} /></label>
        <label className="field">تا تاریخ<input type="date" value={end} min={start} max={todayIso} onChange={e => setEnd(e.target.value)} /></label>
      </div>
      <div className="row">
        <button className="btn soft" onClick={() => shiftWeek(-1)}>هفتهٔ قبل</button>
        <button className="btn soft" onClick={thisWeek}>هفتهٔ جاری</button>
        <button className="btn soft" onClick={() => shiftWeek(1)} disabled={addDays(weekStart(start), 7) > todayIso}>هفتهٔ بعد</button>
        <button className="btn" onClick={exportReport} disabled={busy}>دریافت اکسل</button>
      </div>
      <p className="muted">بازهٔ گزارش: {dateLabel(start + 'T12:00:00')} تا {dateLabel(end + 'T12:00:00')}</p>
      {error && <p className="login-error" role="alert">{error}</p>}
      {notice && <p className="saved-note" role="status">{notice}</p>}
    </Reveal>
    {busy ? <Loading /> : data && <>
      <div className="report-cards">{data.cards.map(card =>
        <div className="card report-card" key={card.label}>
          <span>{card.label}</span><strong>{fa(card.value)}{card.unit ? ' ' + card.unit : ''}</strong>
        </div>)}</div>
      <Reveal className="card">
        <label className="field">جست‌وجوی عضو<input value={search} onChange={e => setSearch(e.target.value)} placeholder="نام یا کد گروهی" /></label>
        {members.length ? <div className="report-scroll"><table>
          <thead><tr><th>نام</th><th>کد گروهی</th>{data.columns.map(column => <th key={column.key}>{column.label}</th>)}</tr></thead>
          <tbody>{members.map(row => <tr key={row.code}><td>{row.name}</td><td>{row.code}</td>
            {data.columns.map(column => <td key={column.key}>{row[column.key] === null ? '—' : fa(Number(row[column.key]))}</td>)}</tr>)}</tbody>
        </table></div> : <p>در این بازه یا برای این جست‌وجو عضوی یافت نشد.</p>}
      </Reveal>
    </>}
  </>;
}

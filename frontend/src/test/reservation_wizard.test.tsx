import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { ReservationWizardModal } from '../components/ReservationWizardModal';
import api from '../services/api';
import { localDateISO } from '../utils/format';

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api');
  return { ...actual, default: { get: vi.fn(), post: vi.fn() } };
});
// A new object on every call, like a profile refresh: the wizard must not loop or reset input.
vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({ user: { id: 'u1', name: 'Jo Tester', email: 'jo@example.com', role: 'USER' } }),
}));
const mockShowToast = vi.fn();
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ showToast: mockShowToast }) }));

const vehicle = {
  id: 'v1', make: 'Kia', model: 'EV6', category: 'Electric', price: 52000.1, quantity: 2, year: 2024,
  fuel_type: 'Electric', transmission: 'Automatic', created_at: '', updated_at: '',
};

const field = (name: string) => document.querySelector(`[name="${name}"]`) as HTMLInputElement;
const set = (name: string, value: string) => fireEvent.change(field(name), { target: { name, value } });
const next = () => userEvent.click(screen.getByRole('button', { name: /^next/i }));

const renderWizard = () =>
  render(
    <MemoryRouter initialEntries={['/vehicles/v1']}>
      <Routes>
        <Route
          path="/vehicles/v1"
          element={<ReservationWizardModal vehicle={vehicle as never} isOpen onClose={() => {}} onSuccess={() => {}} />}
        />
        <Route path="/my-purchases" element={<div>My Purchases Page</div>} />
      </Routes>
    </MemoryRouter>,
  );

const fillToReview = async () => {
  set('customer_name', 'Jo Tester');
  set('customer_email', 'jo@example.com');
  set('phone', '+1 555 010 0100');
  await next();
  set('address_line', '1 Test Street');
  set('city', 'Testville');
  set('state', 'TS');
  set('country', 'Testland');
  set('postal_code', '12345');
  await next();
  set('govt_id_number', 'TESTID99887766');
  set('date_of_birth', '1990-04-01');
  await next();
  set('preferred_visit_date', '2099-01-15');
};

describe('ReservationWizardModal', () => {
  beforeEach(() => vi.clearAllMocks());

  it('rejects an invalid phone number', async () => {
    renderWizard();
    set('customer_name', 'Jo Tester');
    set('customer_email', 'jo@example.com');
    set('phone', 'call me');
    await next();
    expect(screen.getByText(/valid phone number/i)).toBeInTheDocument();
  });

  it('rejects a birth date in the future and a past visit date', async () => {
    renderWizard();
    set('customer_name', 'Jo Tester');
    set('customer_email', 'jo@example.com');
    set('phone', '+1 555 010 0100');
    await next();
    for (const [name, value] of [['address_line', 'a'], ['city', 'b'], ['state', 'c'], ['country', 'd'], ['postal_code', '1']]) set(name, value);
    await next();
    set('govt_id_number', 'TESTID99887766');
    set('date_of_birth', localDateISO());
    await next();
    expect(screen.getByText(/date of birth must be in the past/i)).toBeInTheDocument();
    set('date_of_birth', '1990-04-01');
    await next();
    set('preferred_visit_date', '2000-01-01');
    await next();
    expect(screen.getByText(/visit date cannot be in the past/i)).toBeInTheDocument();
  });

  it('submits the visit slot that is displayed, masks the ID and links to My Reservations', async () => {
    vi.mocked(api.post).mockResolvedValue({ data: { reservation_number: 'RES-1', reservation_status: 'Reservation Submitted' } });
    renderWizard();
    await fillToReview();

    const slot = field('preferred_visit_time') as unknown as HTMLSelectElement;
    const shown = slot.options[slot.selectedIndex].value;
    await next(); // to review

    expect(document.body.textContent).not.toContain('TESTID99887766');
    expect(document.body.textContent).toContain('7766');

    await userEvent.click(screen.getByRole('checkbox'));
    await userEvent.click(screen.getByRole('button', { name: /submit reservation/i }));

    const payload = vi.mocked(api.post).mock.calls[0][1] as Record<string, unknown>;
    expect(payload.preferred_visit_time).toBe(shown);
    expect(payload.govt_id_number).toBe('TESTID99887766'); // sent to the API, encrypted server-side

    await userEvent.click(await screen.findByRole('button', { name: /my reservations/i }));
    expect(screen.getByText('My Purchases Page')).toBeInTheDocument();
  });
});

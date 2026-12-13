import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import MyPurchases from '../pages/MyPurchases';
import api from '../services/api';

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api');
  return { ...actual, default: { get: vi.fn(), post: vi.fn() } };
});
vi.mock('../layouts/MainLayout', () => ({
  default: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));
vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({ user: { id: 'u1', name: 'Jo', email: 'jo@example.com', role: 'USER' } }),
}));
const mockShowToast = vi.fn();
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ showToast: mockShowToast }) }));

const purchase = (overrides: Record<string, unknown> = {}) => ({
  id: 'p1',
  user_id: 'u1',
  vehicle_id: 'v1',
  vehicle_name: 'Kia EV6',
  manufacturer: 'Kia',
  model: 'EV6',
  variant: 'GT',
  purchase_price: 52000.1,
  quantity: 1,
  status: 'Reservation Submitted',
  purchase_date: '2026-07-11T08:00:00Z',
  created_at: '2026-07-11T08:00:00Z',
  updated_at: '2026-07-11T08:00:00Z',
  reservation_number: 'RES-20260711-ABC',
  can_cancel: true,
  timeline: [],
  ...overrides,
});

const mockGet = (purchases: unknown[], total = purchases.length) => {
  vi.mocked(api.get).mockImplementation(async (url: string) => {
    if (url === '/api/purchases/my-purchases') return { data: purchases, headers: { 'x-total-count': String(total) } };
    return { data: [], headers: {} };
  });
};

describe('MyPurchases', () => {
  beforeEach(() => vi.clearAllMocks());

  it('shows exact prices and a cancel action only when allowed', async () => {
    mockGet([purchase(), purchase({ id: 'p2', reservation_number: 'RES-2', status: 'Payment Received', can_cancel: false })]);
    render(<MemoryRouter><MyPurchases /></MemoryRouter>);
    expect(await screen.findAllByText('$52,000.10')).toHaveLength(2);
    expect(screen.getAllByRole('button', { name: /^cancel$/i })).toHaveLength(1);
  });

  it('cancels a reservation after confirmation', async () => {
    mockGet([purchase()]);
    vi.mocked(api.post).mockResolvedValue({ data: purchase({ status: 'Cancelled', can_cancel: false }) });
    render(<MemoryRouter><MyPurchases /></MemoryRouter>);

    await userEvent.click(await screen.findByRole('button', { name: /^cancel$/i }));
    const dialog = screen.getByRole('dialog');
    await userEvent.type(within(dialog).getByLabelText(/reason/i), 'Found another car');
    await userEvent.click(within(dialog).getByRole('button', { name: /cancel reservation/i }));

    expect(api.post).toHaveBeenCalledWith('/api/purchases/p1/cancel', { reason: 'Found another car' });
    expect(mockShowToast).toHaveBeenCalledWith(expect.stringMatching(/cancelled/i), 'success');
    await waitFor(() => expect(screen.queryByRole('button', { name: /^cancel$/i })).not.toBeInTheDocument());
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows the server reason when cancellation is refused', async () => {
    mockGet([purchase()]);
    vi.mocked(api.post).mockRejectedValue({ response: { status: 409, data: { detail: 'Reservation can no longer be cancelled' } } });
    render(<MemoryRouter><MyPurchases /></MemoryRouter>);
    await userEvent.click(await screen.findByRole('button', { name: /^cancel$/i }));
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: /cancel reservation/i }));
    expect(mockShowToast).toHaveBeenCalledWith('Reservation can no longer be cancelled', 'error');
  });

  it('requests pages from the server', async () => {
    mockGet([purchase()], 25);
    render(<MemoryRouter><MyPurchases /></MemoryRouter>);
    expect(await screen.findByText('Showing 1-10 of 25')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /next page/i }));
    expect(api.get).toHaveBeenCalledWith('/api/purchases/my-purchases', { params: { limit: 10, offset: 10 } });
  });

  it('offers a retry when loading fails', async () => {
    vi.mocked(api.get).mockRejectedValue({ response: { status: 503, data: { detail: 'Service temporarily unavailable' } } });
    render(<MemoryRouter><MyPurchases /></MemoryRouter>);
    expect(await screen.findByRole('alert')).toHaveTextContent('Service temporarily unavailable');
    expect(screen.getByRole('button', { name: /try again/i })).toBeInTheDocument();
  });
});

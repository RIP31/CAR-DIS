import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import ForgotPassword from '../pages/ForgotPassword';
import ResetPassword from '../pages/ResetPassword';
import VerifyEmail from '../pages/VerifyEmail';
import Pagination from '../components/Pagination';
import api from '../services/api';

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api');
  return { ...actual, default: { get: vi.fn(), post: vi.fn() } };
});

const mockShowToast = vi.fn();
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ showToast: mockShowToast }) }));
const mockRefreshUser = vi.fn();
vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({ user: null, refreshUser: mockRefreshUser }),
}));

const renderAt = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="/verify-email" element={<VerifyEmail />} />
        <Route path="/login" element={<div>Login Page</div>} />
      </Routes>
    </MemoryRouter>,
  );

describe('ForgotPassword', () => {
  beforeEach(() => vi.clearAllMocks());

  it('requests a reset link and shows the neutral confirmation', async () => {
    vi.mocked(api.post).mockResolvedValue({ data: { detail: 'If an account exists for that email, a password reset link has been sent.' } });
    renderAt('/forgot-password');
    await userEvent.type(screen.getByLabelText(/email address/i), 'me@example.com');
    await userEvent.click(screen.getByRole('button', { name: /send reset link/i }));
    expect(api.post).toHaveBeenCalledWith('/api/auth/password/forgot', { email: 'me@example.com' });
    expect(await screen.findByText(/If an account exists/)).toBeInTheDocument();
  });

  it('shows rate-limit errors clearly', async () => {
    vi.mocked(api.post).mockRejectedValue({ response: { status: 429, data: {} } });
    renderAt('/forgot-password');
    await userEvent.type(screen.getByLabelText(/email address/i), 'me@example.com');
    await userEvent.click(screen.getByRole('button', { name: /send reset link/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/Too many attempts/);
  });
});

describe('ResetPassword', () => {
  beforeEach(() => vi.clearAllMocks());

  it('rejects a missing token', () => {
    renderAt('/reset-password');
    expect(screen.getByRole('alert')).toHaveTextContent(/missing its token/);
  });

  it('validates the password before submitting', async () => {
    renderAt('/reset-password?token=abc123abc123abc123');
    await userEvent.type(screen.getByLabelText(/^new password/i), 'lettersonly');
    await userEvent.type(screen.getByLabelText(/confirm password/i), 'lettersonly');
    await userEvent.click(screen.getByRole('button', { name: /update password/i }));
    expect(screen.getByRole('alert')).toHaveTextContent(/letter and one number/);
    expect(api.post).not.toHaveBeenCalled();
  });

  it('rejects mismatched passwords', async () => {
    renderAt('/reset-password?token=abc123abc123abc123');
    await userEvent.type(screen.getByLabelText(/^new password/i), 'Password123');
    await userEvent.type(screen.getByLabelText(/confirm password/i), 'Password124');
    await userEvent.click(screen.getByRole('button', { name: /update password/i }));
    expect(screen.getByRole('alert')).toHaveTextContent(/do not match/);
  });

  it('resets the password and returns to login', async () => {
    vi.mocked(api.post).mockResolvedValue({ data: { detail: 'ok' } });
    renderAt('/reset-password?token=abc123abc123abc123');
    await userEvent.type(screen.getByLabelText(/^new password/i), 'Password123');
    await userEvent.type(screen.getByLabelText(/confirm password/i), 'Password123');
    await userEvent.click(screen.getByRole('button', { name: /update password/i }));
    expect(api.post).toHaveBeenCalledWith('/api/auth/password/reset', { token: 'abc123abc123abc123', new_password: 'Password123' });
    expect(await screen.findByText('Login Page')).toBeInTheDocument();
  });
});

describe('VerifyEmail', () => {
  beforeEach(() => vi.clearAllMocks());

  it('verifies the token once', async () => {
    vi.mocked(api.post).mockResolvedValue({ data: {} });
    renderAt('/verify-email?token=tok123tok123tok123');
    expect(await screen.findByText(/email address is verified/)).toBeInTheDocument();
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it('shows the server error for a bad link', async () => {
    vi.mocked(api.post).mockRejectedValue({ response: { status: 400, data: { detail: 'This link is invalid or has expired.' } } });
    renderAt('/verify-email?token=bad');
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/invalid or has expired/));
  });
});

describe('Pagination', () => {
  it('hides itself for a single page', () => {
    const { container } = render(<Pagination page={1} pageSize={10} total={5} onPageChange={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('pages forward and back within bounds', async () => {
    const onPageChange = vi.fn();
    render(<Pagination page={1} pageSize={10} total={25} onPageChange={onPageChange} />);
    expect(screen.getByText('Showing 1-10 of 25')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /previous page/i })).toBeDisabled();
    await userEvent.click(screen.getByRole('button', { name: /next page/i }));
    expect(onPageChange).toHaveBeenCalledWith(2);
  });
});

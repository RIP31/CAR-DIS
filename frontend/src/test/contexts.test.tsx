import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import { ToastProvider, useToast } from '../context/ToastContext';
import { AuthProvider, useAuth } from '../context/AuthContext';
import api, { setUnauthorizedHandler } from '../services/api';

// Mock the API client
vi.mock('../services/api', () => {
  return {
    default: {
      get: vi.fn(),
      post: vi.fn(),
      interceptors: {
        request: { use: vi.fn() },
        response: { use: vi.fn() },
      },
    },
    setUnauthorizedHandler: vi.fn(),
  };
});

// Helper component to test Toast
const ToastTestComponent = () => {
  const { showToast } = useToast();
  return (
    <button onClick={() => showToast('Test success toast', 'success')}>
      Trigger Toast
    </button>
  );
};

// Helper component to test Auth
const AuthTestComponent = () => {
  const { user, login, logout, sessionExpired } = useAuth();
  return (
    <div>
      <span data-testid="user-name">{user ? user.name : 'Guest'}</span>
      <span data-testid="expired">{sessionExpired ? 'expired' : 'active'}</span>
      <button onClick={() => login('test@example.com', 'password')}>Login</button>
      <button onClick={logout}>Logout</button>
    </div>
  );
};

describe('ToastContext', () => {
  it('should render toast when triggered', async () => {
    render(
      <ToastProvider>
        <ToastTestComponent />
      </ToastProvider>
    );

    const button = screen.getByText('Trigger Toast');
    act(() => {
      button.click();
    });

    expect(screen.getByText('Test success toast')).toBeInTheDocument();
  });
});

describe('AuthContext', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.clearAllMocks();
  });

  it('should login with the session cookie and never store the token', async () => {
    const mockToken = { data: { access_token: 'mock_token' } };
    const mockProfile = { data: { name: 'John Doe', email: 'john@example.com', role: 'USER' } };

    vi.mocked(api.post).mockResolvedValue(mockToken);
    // Initial session probe: not signed in.
    vi.mocked(api.get).mockRejectedValueOnce({ response: { status: 401 } });
    vi.mocked(api.get).mockResolvedValue(mockProfile);

    render(
      <AuthProvider>
        <AuthTestComponent />
      </AuthProvider>
    );

    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.getByTestId('user-name')).toHaveTextContent('Guest');

    const loginButton = screen.getByText('Login');
    await act(async () => {
      loginButton.click();
    });

    expect(api.post).toHaveBeenCalledWith('/api/auth/login', {
      email: 'test@example.com',
      password: 'password',
    });
    expect(localStorage.getItem('token')).toBeNull();
    expect(api.get).toHaveBeenCalledWith('/api/auth/me');
    expect(screen.getByTestId('user-name')).toHaveTextContent('John Doe');
  });

  it('should restore the session, then clear user and legacy token on logout', async () => {
    localStorage.setItem('token', 'legacy_token');
    vi.mocked(api.post).mockResolvedValue({ data: {} });
    const mockProfile = { data: { name: 'John Doe', email: 'john@example.com', role: 'USER' } };
    vi.mocked(api.get).mockResolvedValue(mockProfile);

    render(
      <AuthProvider>
        <AuthTestComponent />
      </AuthProvider>
    );

    // Wait for profile fetch
    await act(async () => {
      await Promise.resolve();
    });

    expect(screen.getByTestId('user-name')).toHaveTextContent('John Doe');
    expect(localStorage.getItem('token')).toBeNull();

    const logoutButton = screen.getByText('Logout');
    await act(async () => {
      logoutButton.click();
    });

    expect(api.post).toHaveBeenCalledWith('/api/auth/logout');
    expect(screen.getByTestId('user-name')).toHaveTextContent('Guest');
  });

  it('should mark the session expired when an authenticated request returns 401', async () => {
    const mockProfile = { data: { name: 'John Doe', email: 'john@example.com', role: 'USER' } };
    vi.mocked(api.get).mockResolvedValue(mockProfile);

    render(
      <AuthProvider>
        <AuthTestComponent />
      </AuthProvider>
    );
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.getByTestId('user-name')).toHaveTextContent('John Doe');

    const handler = vi.mocked(setUnauthorizedHandler).mock.calls.find(([h]) => typeof h === 'function')?.[0];
    expect(handler).toBeTypeOf('function');
    await act(async () => {
      handler!();
    });

    expect(screen.getByTestId('user-name')).toHaveTextContent('Guest');
    expect(screen.getByTestId('expired')).toHaveTextContent('expired');
  });
});

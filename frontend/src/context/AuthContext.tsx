import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import api, { setUnauthorizedHandler } from '../services/api';
import type { User } from '../types';

interface AuthContextType {
  user: User | null;
  loading: boolean;
  /** True after an authenticated request was rejected because the session expired. */
  sessionExpired: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (name: string, email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  clearSessionExpired: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

// Tokens used to be kept in localStorage; remove any leftover copy.
const LEGACY_TOKEN_KEY = 'token';

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [sessionExpired, setSessionExpired] = useState(false);

  const fetchProfile = useCallback(async () => {
    try {
      const response = await api.get<User>('/api/auth/me');
      setUser(response.data);
    } catch {
      // 401 simply means "not signed in"; never log the response (it may contain personal data).
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    try {
      localStorage.removeItem(LEGACY_TOKEN_KEY);
    } catch {
      /* storage unavailable */
    }
    fetchProfile();
  }, [fetchProfile]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser((current) => {
        if (current) setSessionExpired(true);
        return null;
      });
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  const login = async (email: string, password: string) => {
    // The server sets the HttpOnly session cookie; the token in the body is ignored.
    await api.post('/api/auth/login', { email, password });
    setSessionExpired(false);
    await fetchProfile();
  };

  // Public registration never sends a role: the server always creates USER accounts.
  const register = async (name: string, email: string, password: string) => {
    await api.post('/api/auth/register', { name, email, password });
  };

  const logout = async () => {
    try {
      await api.post('/api/auth/logout');
    } catch {
      /* cookies are cleared server-side when reachable; local state is cleared regardless */
    }
    setUser(null);
    setSessionExpired(false);
    setLoading(false);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        sessionExpired,
        login,
        register,
        logout,
        refreshUser: fetchProfile,
        clearSessionExpired: () => setSessionExpired(false),
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};

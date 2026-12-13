import React, { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { MailCheck } from 'lucide-react';
import api, { getErrorMessage } from '../services/api';
import { useAuth } from '../context/AuthContext';
import AuthCard, { FormError, FormSuccess } from '../components/AuthCard';

const VerifyEmail: React.FC = () => {
  const [params] = useSearchParams();
  const token = params.get('token') || '';
  const { user, refreshUser } = useAuth();
  const [status, setStatus] = useState<'pending' | 'done' | 'error'>(token ? 'pending' : 'error');
  const [error, setError] = useState<string | null>(token ? null : 'This verification link is missing its token.');
  const started = useRef(false);

  useEffect(() => {
    // Tokens are single use: guard against React StrictMode's double effect.
    if (!token || started.current) return;
    started.current = true;
    api
      .post('/api/auth/verify-email', { token })
      .then(async () => {
        setStatus('done');
        if (user) await refreshUser();
      })
      .catch((err) => {
        setStatus('error');
        setError(getErrorMessage(err, 'This link is invalid or has expired.'));
      });
  }, [token, user, refreshUser]);

  return (
    <AuthCard icon={<MailCheck className="h-5 w-5" />} title="Email verification">
      {status === 'pending' && <p className="text-center text-sm text-slate-500">Verifying your email address...</p>}
      <FormSuccess message={status === 'done' ? 'Your email address is verified. You can now reserve vehicles.' : null} />
      <FormError message={status === 'error' ? error : null} />
      <div className="mt-6 text-center text-xs text-slate-500 font-semibold space-x-4">
        <Link to="/vehicles" className="text-blue-600 hover:text-blue-700 font-bold">Browse vehicles</Link>
        {status === 'error' && user && (
          <Link to="/profile" className="text-blue-600 hover:text-blue-700 font-bold">Send a new link</Link>
        )}
      </div>
    </AuthCard>
  );
};

export default VerifyEmail;

import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Lock } from 'lucide-react';
import api, { getErrorMessage } from '../services/api';
import { useToast } from '../context/ToastContext';
import { validatePassword } from '../utils/format';
import AuthCard, { FormError, inputClass, Spinner, submitClass } from '../components/AuthCard';

const ResetPassword: React.FC = () => {
  const [params] = useSearchParams();
  const token = params.get('token') || '';
  const navigate = useNavigate();
  const { showToast } = useToast();
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(token ? null : 'This reset link is missing its token. Please request a new one.');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const problem = validatePassword(password) || (password !== confirm ? 'Passwords do not match' : null);
    if (problem) {
      setError(problem);
      return;
    }
    setError(null);
    setLoading(true);
    try {
      await api.post('/api/auth/password/reset', { token, new_password: password });
      showToast('Password updated. Please sign in with your new password.', 'success');
      navigate('/login', { replace: true });
    } catch (err) {
      setError(getErrorMessage(err, 'Could not reset your password. Please request a new link.'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthCard icon={<Lock className="h-5 w-5" />} title="Choose a new password" subtitle="Use at least 8 characters with a letter and a number">
      <FormError message={error} />
      {token && (
        <form onSubmit={handleSubmit} className="space-y-5">
          <div className="space-y-1.5">
            <label htmlFor="new-password" className="block text-xs font-bold text-slate-500 uppercase tracking-wider">
              New password
            </label>
            <input
              id="new-password"
              type="password"
              required
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={inputClass}
            />
          </div>
          <div className="space-y-1.5">
            <label htmlFor="confirm-password" className="block text-xs font-bold text-slate-500 uppercase tracking-wider">
              Confirm password
            </label>
            <input
              id="confirm-password"
              type="password"
              required
              autoComplete="new-password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              className={inputClass}
            />
          </div>
          <button type="submit" disabled={loading} className={submitClass}>
            {loading ? <Spinner /> : 'Update password'}
          </button>
        </form>
      )}
      <div className="mt-8 text-center text-xs text-slate-500 font-semibold">
        <Link to="/forgot-password" className="text-blue-600 hover:text-blue-700 font-bold">
          Request a new link
        </Link>
      </div>
    </AuthCard>
  );
};

export default ResetPassword;

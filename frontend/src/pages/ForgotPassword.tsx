import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { KeyRound } from 'lucide-react';
import api, { getErrorMessage } from '../services/api';
import AuthCard, { FormError, FormSuccess, inputClass, Spinner, submitClass } from '../components/AuthCard';

const ForgotPassword: React.FC = () => {
  const [email, setEmail] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const response = await api.post<{ detail: string }>('/api/auth/password/forgot', { email: email.trim() });
      setSent(response.data.detail);
    } catch (err) {
      setError(getErrorMessage(err, 'Could not send the reset email. Please try again.'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthCard icon={<KeyRound className="h-5 w-5" />} title="Forgot password" subtitle="We'll email you a link to choose a new password">
      <FormError message={error} />
      <FormSuccess message={sent} />
      {!sent && (
        <form onSubmit={handleSubmit} className="space-y-5">
          <div className="space-y-1.5">
            <label htmlFor="email" className="block text-xs font-bold text-slate-500 uppercase tracking-wider">
              Email Address
            </label>
            <input
              id="email"
              type="email"
              required
              autoComplete="email"
              placeholder="name@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className={inputClass}
            />
          </div>
          <button type="submit" disabled={loading} className={submitClass}>
            {loading ? <Spinner /> : 'Send reset link'}
          </button>
        </form>
      )}
      <div className="mt-8 text-center text-xs text-slate-500 font-semibold">
        Remembered it?{' '}
        <Link to="/login" className="text-blue-600 hover:text-blue-700 font-bold ml-1">
          Back to sign in
        </Link>
      </div>
    </AuthCard>
  );
};

export default ForgotPassword;

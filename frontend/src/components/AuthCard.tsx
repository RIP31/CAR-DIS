import React from 'react';
import { Link } from 'react-router-dom';
import { AlertCircle, ArrowLeft, Car, CheckCircle } from 'lucide-react';

interface AuthCardProps {
  icon: React.ReactNode;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}

/** Shared shell for the sign-in style pages (same look as Login/Register). */
const AuthCard: React.FC<AuthCardProps> = ({ icon, title, subtitle, children }) => (
  <div className="flex min-h-screen items-center justify-center bg-[#f8f9fa] px-4 py-12 relative overflow-hidden text-slate-800">
    <div className="absolute top-1/4 left-1/2 -translate-x-1/2 h-[350px] w-[500px] bg-blue-500/5 blur-[120px] rounded-full z-0 pointer-events-none" />
    <div className="absolute top-8 left-8 flex items-center justify-between w-[calc(100%-4rem)] max-w-7xl">
      <Link to="/" className="text-slate-900 font-['Outfit'] font-extrabold uppercase tracking-wider text-xl flex items-center gap-2">
        <Car className="h-6 w-6 text-blue-600" />
        CAR-DIS
      </Link>
      <Link to="/" className="text-xs uppercase font-bold text-slate-500 hover:text-slate-950 transition-colors flex items-center gap-1">
        <ArrowLeft className="h-4 w-4" />
        Back to Catalog
      </Link>
    </div>
    <div className="w-full max-w-md animate-fade-in-up z-10">
      <div className="bg-white p-8 rounded-3xl shadow-xl relative border border-slate-200">
        <div className="flex flex-col items-center mb-8 text-center">
          <div className="h-12 w-12 bg-blue-50 border border-blue-100 rounded-2xl flex items-center justify-center mb-3 text-blue-600">
            {icon}
          </div>
          <h2 className="text-2xl font-bold text-slate-900 tracking-tight">{title}</h2>
          {subtitle && <p className="text-xs text-slate-500 mt-1">{subtitle}</p>}
        </div>
        {children}
      </div>
    </div>
  </div>
);

export const FormError: React.FC<{ message: string | null }> = ({ message }) =>
  message ? (
    <div role="alert" className="mb-6 flex items-start gap-2.5 bg-rose-50 border border-rose-100 p-4 rounded-xl text-rose-700 text-xs leading-relaxed">
      <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-rose-600" />
      <span>{message}</span>
    </div>
  ) : null;

export const FormSuccess: React.FC<{ message: string | null }> = ({ message }) =>
  message ? (
    <div role="status" className="mb-6 flex items-start gap-2.5 bg-emerald-50 border border-emerald-100 p-4 rounded-xl text-emerald-700 text-xs leading-relaxed">
      <CheckCircle className="h-4 w-4 shrink-0 mt-0.5 text-emerald-600" />
      <span>{message}</span>
    </div>
  ) : null;

export const inputClass =
  'w-full bg-white border border-slate-200 text-slate-950 rounded-xl py-3 px-4 text-sm outline-none transition-all placeholder:text-slate-400 focus:border-blue-600/30';

export const submitClass =
  'w-full bg-slate-900 hover:bg-slate-800 disabled:bg-slate-100 text-white disabled:text-slate-400 rounded-xl py-3.5 font-bold text-xs uppercase tracking-wider transition-all shadow-md shadow-slate-900/10 mt-6 cursor-pointer flex items-center justify-center border-none';

export const Spinner: React.FC = () => (
  <div className="h-4 w-4 animate-spin rounded-full border-2 border-slate-300 border-t-white" />
);

export default AuthCard;

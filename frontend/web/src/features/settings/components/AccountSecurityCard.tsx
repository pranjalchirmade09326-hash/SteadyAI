'use client';

import { useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import { useAuth } from '@/auth';
import { createApiClient } from '@/lib/api';

export function AccountSecurityCard() {
  const { token, logout } = useAuth();
  const router = useRouter();
  const api = useMemo(() => createApiClient(token ?? undefined), [token]);
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [deletionOpen, setDeletionOpen] = useState(false);
  const [savingPassword, setSavingPassword] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function changePassword(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    setSavingPassword(true);
    try {
      const result = await api.post<{ message: string }, { currentPassword: string; newPassword: string }>('/api/user/password', {
        body: { currentPassword, newPassword }
      });
      setMessage(result.message);
      setCurrentPassword('');
      setNewPassword('');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update your password.');
    } finally {
      setSavingPassword(false);
    }
  }

  async function deleteAccount(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setDeleting(true);
    try {
      await api.post<{ message: string }, { confirmation: string }>('/api/user/account/delete', { body: { confirmation } });
      logout({ redirectTo: '/sign-in' });
      router.replace('/sign-in?accountDeleted=true');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not delete your account.');
      setDeleting(false);
    }
  }

  return (
    <section className="rounded-3xl border border-[#ead9ca] bg-white p-5 shadow-sm sm:p-6">
      <h3 className="text-xl font-bold text-[#1d140d]">Account & security</h3>
      <p className="mt-1 text-sm text-[#5f5145]">Update your password and manage access to your account.</p>
      <form onSubmit={changePassword} className="mt-4 grid gap-3 sm:grid-cols-2">
        <label className="text-sm font-medium text-[#4e4035]">Current password<input type="password" autoComplete="current-password" required value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} className="mt-1 w-full rounded-xl border border-[#ead9ca] px-3 py-2.5" /></label>
        <label className="text-sm font-medium text-[#4e4035]">New password<input type="password" autoComplete="new-password" minLength={8} maxLength={128} required value={newPassword} onChange={(event) => setNewPassword(event.target.value)} className="mt-1 w-full rounded-xl border border-[#ead9ca] px-3 py-2.5" /></label>
        <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
          <button type="submit" disabled={savingPassword} className="rounded-xl bg-[#1d140d] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#7a4b28] disabled:opacity-60">{savingPassword ? 'Updating…' : 'Update password'}</button>
        </div>
      </form>
      {message ? <p role="status" className="mt-3 text-sm text-emerald-700">{message}</p> : null}
      {error ? <p role="alert" className="mt-3 text-sm text-red-700">{error}</p> : null}

      <div className="mt-6 border-t border-[#ead9ca] pt-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div><h4 className="font-semibold text-[#1d140d]">Delete account</h4><p className="mt-1 text-sm text-[#5f5145]">Removes personal wellness data and disables access. Community contributions remain attributed to a deleted account.</p></div>
          <button type="button" onClick={() => { setDeletionOpen((open) => !open); setConfirmation(''); setError(null); }}
            className="shrink-0 rounded-xl border border-red-200 px-4 py-2.5 text-sm font-semibold text-red-700 hover:bg-red-50">{deletionOpen ? 'Cancel' : 'Delete account'}</button>
        </div>
        {deletionOpen ? (
          <form onSubmit={deleteAccount} className="mt-4 rounded-2xl border border-red-200 bg-red-50/60 p-4">
            <p className="text-sm font-medium text-red-900">This cannot be undone. Type <strong>DELETE MY ACCOUNT</strong> to confirm.</p>
            <div className="mt-3 flex flex-col gap-2 sm:flex-row">
              <input value={confirmation} onChange={(event) => setConfirmation(event.target.value)} aria-label="Type DELETE MY ACCOUNT" className="min-w-0 flex-1 rounded-xl border border-red-200 bg-white px-3 py-2 text-sm" />
              <button type="submit" disabled={deleting || confirmation !== 'DELETE MY ACCOUNT'} className="rounded-xl bg-red-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{deleting ? 'Deleting…' : 'Permanently delete'}</button>
            </div>
          </form>
        ) : null}
      </div>
    </section>
  );
}

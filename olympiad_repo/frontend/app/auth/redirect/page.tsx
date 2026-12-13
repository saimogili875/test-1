'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { useUser } from '@clerk/nextjs';
import { Loader2 } from 'lucide-react';
import { useAuth } from '@/hooks/use-auth';

export default function AuthRedirectPage() {
  const router = useRouter();
  const { user, isLoaded } = useUser();
  const { refresh } = useAuth();

  useEffect(() => {
    let active = true;
    if (!isLoaded) return;
    if (!user) {
      router.replace('/sign-in');
      return;
    }

    const syncAndRedirect = async () => {
      // Ensure Django provisions User + StudentProfile + student_code on first Clerk login
      const syncedUser = await refresh().catch(() => null);
      if (!active) return;

      const role = (
        syncedUser?.role ||
        (user.publicMetadata?.role as string) ||
        'student'
      ).toLowerCase();

      if (role === 'admin' || role === 'teacher') {
        router.replace('/admin');
      } else {
        router.replace('/');
      }
    };

    syncAndRedirect();
    return () => {
      active = false;
    };
  }, [user, isLoaded, router, refresh]);

  return (
    <div className="min-h-screen bg-[#071328] flex items-center justify-center text-slate-100">
      <div className="flex items-center gap-3">
        <Loader2 className="w-6 h-6 animate-spin text-indigo-400" />
        <span className="text-sm font-medium">Redirecting to your dashboard…</span>
      </div>
    </div>
  );
}

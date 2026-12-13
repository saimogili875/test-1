'use client';

import React, { useState, Suspense } from 'react';
import { useParams, useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { ArrowLeft, FileText, CheckCircle2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { SecureDocumentViewer } from '@/components/viewer/SecureDocumentViewer';

function StudyViewContent() {
  const params = useParams();
  const searchParams = useSearchParams();
  const router = useRouter();

  const itemId = typeof params?.itemId === 'string' ? params.itemId : Array.isArray(params?.itemId) ? params.itemId[0] : '';
  const initialSolution = searchParams.get('solution') === '1';
  const [isSolution, setIsSolution] = useState<boolean>(initialSolution);

  if (!itemId) {
    return (
      <div className="min-h-screen bg-slate-950 flex flex-col items-center justify-center p-4 text-slate-300">
        <p className="mb-4">Invalid document identifier.</p>
        <Link href="/study">
          <Button variant="outline">Back to Modules & Notes</Button>
        </Link>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-950 flex flex-col text-slate-100">
      {/* Top Bar */}
      <header className="sticky top-0 z-40 bg-slate-900/95 backdrop-blur-md border-b border-slate-800 px-4 py-3 flex items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link href="/study">
            <Button
              variant="ghost"
              size="sm"
              className="text-slate-400 hover:text-white hover:bg-slate-800 gap-1.5"
            >
              <ArrowLeft className="w-4 h-4" />
              <span className="hidden sm:inline">Back to Study</span>
            </Button>
          </Link>
          <div className="h-4 w-px bg-slate-700 hidden sm:block" />
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-200">
            <FileText className="w-4 h-4 text-blue-400" />
            <span>Document Viewer</span>
          </div>
        </div>

        {/* Toggle Solution / Main Document */}
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant={!isSolution ? 'secondary' : 'ghost'}
            onClick={() => setIsSolution(false)}
            className={`text-xs h-8 ${!isSolution ? 'bg-blue-600 text-white hover:bg-blue-500' : 'text-slate-400 hover:text-white'}`}
          >
            Document
          </Button>
          <Button
            size="sm"
            variant={isSolution ? 'secondary' : 'ghost'}
            onClick={() => setIsSolution(true)}
            className={`text-xs h-8 gap-1.5 ${isSolution ? 'bg-emerald-600 text-white hover:bg-emerald-500' : 'text-slate-400 hover:text-white'}`}
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            Solution PDF
          </Button>
        </div>
      </header>

      {/* Main Secure Viewer Container */}
      <main className="flex-1 flex flex-col items-center justify-center p-2 sm:p-6 max-w-6xl w-full mx-auto">
        <SecureDocumentViewer
          itemId={itemId}
          isSolution={isSolution}
          onClose={() => router.push('/study')}
        />
      </main>
    </div>
  );
}

export default function StudyViewPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-slate-950 text-slate-400 p-16 text-center">Loading document viewer...</div>}>
      <StudyViewContent />
    </Suspense>
  );
}

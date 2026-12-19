'use client';

import { useAuth } from '@/auth';
import { useCommunityFeed } from '@/features/community';
import Link from 'next/link';

export function CommunityPromptCard() {
    const { token } = useAuth();
    const { posts, isLoading, sampleFeed } = useCommunityFeed({ token, enabled: true });

    const latestPost = posts?.[0];

    return (
        <div className="rounded-2xl border border-white/70 bg-white/50 p-4 shadow-sm">
            <div className="flex items-center justify-between">
                <h3 className="text-lg font-semibold">Community</h3>
                <div className="flex items-center gap-2">
                    {sampleFeed ? <span className="rounded-full bg-[#f3e7da] px-2 py-1 text-[10px] font-bold text-[#7a4b28]">Sample</span> : null}
                    <Link href="/community" className="text-sm font-medium text-[#7a4b28] hover:underline">
                        View Feed &rarr;
                    </Link>
                </div>
            </div>
            {isLoading ? (
                 <p className="mt-2 text-sm text-[#5f5145]">Loading feed...</p>
            ) : latestPost ? (
                <div className="mt-4 rounded-lg bg-white/50 p-3">
                    <p className="text-sm font-medium">{(latestPost.author.displayName || latestPost.author.username) || 'A member'} shared a {latestPost.type?.toLowerCase()}:</p>
                    <p className="mt-1 text-sm text-ellipsis overflow-hidden whitespace-nowrap text-[#5f5145]">
                        {latestPost.content}
                    </p>
                </div>
            ) : (
                <p className="mt-2 text-sm text-[#5f5145]">No community posts yet. Be the first!</p>
            )}
        </div>
    );
}

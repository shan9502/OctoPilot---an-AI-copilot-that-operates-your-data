import React, { useState, useEffect, useRef } from 'react';
import type { ChatMessage } from '../types';

export type FluffyState =
  | 'idle'
  | 'talking'
  | 'wave'
  | 'wink'
  | 'happy'
  | 'thumbs_up'
  | 'cuddle'
  | 'celebrate'
  | 'dance'
  | 'thinking'
  | 'idea'
  | 'confused'
  | 'cool'
  | 'work'
  | 'coffee_break'
  | 'sleep'
  | 'read'
  | 'search'
  | 'point'
  | 'hello'
  | 'shy'
  | 'excited'
  | 'angry';

export const ALL_FLUFFY_STATES: FluffyState[] = [
  'idle',
  'talking',
  'wave',
  'wink',
  'happy',
  'thumbs_up',
  'cuddle',
  'celebrate',
  'dance',
  'thinking',
  'idea',
  'confused',
  'cool',
  'work',
  'coffee_break',
  'sleep',
  'read',
  'search',
  'point',
  'hello',
  'shy',
  'excited',
  'angry',
];

export function getFluffyUrl(state: FluffyState, format: 'webp' | 'gif' | 'png' | 'png_256' = 'webp'): string {
  const ext = format === 'gif' ? 'gif' : format === 'webp' ? 'webp' : 'png';
  const folder = format === 'png_256' ? 'png_256' : format === 'png' ? 'png' : format;
  return `/fluffy/${folder}/${state}.${ext}`;
}

// Preload primary states once
let isPreloaded = false;
export function preloadFluffyStates(states: FluffyState[] = ['idle', 'talking', 'thinking', 'wave', 'thumbs_up', 'idea', 'confused', 'work', 'celebrate']) {
  if (isPreloaded || typeof window === 'undefined') return;
  isPreloaded = true;
  states.forEach((s) => {
    const img = new Image();
    img.src = getFluffyUrl(s, 'webp');
  });
}

export interface FluffyAvatarProps {
  state?: FluffyState;
  size?: number | string;
  className?: string;
  format?: 'webp' | 'gif' | 'png' | 'png_256';
  alt?: string;
  interactive?: boolean;
  onClick?: () => void;
  title?: string;
}

export const FluffyAvatar: React.FC<FluffyAvatarProps> = ({
  state = 'idle',
  size = 32,
  className = '',
  format = 'webp',
  alt = 'Fluffy Agent Avatar',
  interactive = false,
  onClick,
  title,
}) => {
  const [currentState, setCurrentState] = useState<FluffyState>(state);
  const [useFallback, setUseFallback] = useState<boolean>(false);
  const flashTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Sync state if controlled from outside
  useEffect(() => {
    setCurrentState(state);
  }, [state]);

  // Preload on mount
  useEffect(() => {
    preloadFluffyStates();
    return () => {
      if (flashTimer.current) clearTimeout(flashTimer.current);
    };
  }, []);

  const handleClick = (e: React.MouseEvent) => {
    if (onClick) {
      onClick();
    }
    if (interactive) {
      e.stopPropagation();
      // Cycle to a fun reaction state and return after 2.5s
      const reactions: FluffyState[] = ['thumbs_up', 'celebrate', 'wink', 'dance', 'cuddle', 'cool', 'excited'];
      const nextReaction = reactions[Math.floor(Math.random() * reactions.length)];
      if (flashTimer.current) clearTimeout(flashTimer.current);
      setCurrentState(nextReaction);
      flashTimer.current = setTimeout(() => {
        setCurrentState(state);
      }, 2500);
    }
  };

  const imgSize = typeof size === 'number' ? `${size}px` : size;
  const currentFormat = useFallback ? 'gif' : format;
  const src = getFluffyUrl(currentState, currentFormat);

  return (
    <div
      className={`fluffy-avatar-wrapper ${interactive ? 'fluffy-avatar-interactive' : ''} ${className}`}
      style={{ width: imgSize, height: imgSize }}
      onClick={handleClick}
      title={title || (interactive ? 'Click Fluffy for a reaction!' : `Fluffy: ${currentState}`)}
    >
      <img
        src={src}
        alt={alt}
        className="fluffy-avatar-img"
        style={{ width: imgSize, height: imgSize }}
        loading="lazy"
        onError={() => {
          // If webp fails to render on an older viewer, fallback to gif
          if (!useFallback && format === 'webp') {
            setUseFallback(true);
          }
        }}
      />
    </div>
  );
};

/**
 * Intelligently choose an avatar expression based on the assistant's response content.
 */
export function determineMessageFluffyState(message: ChatMessage): FluffyState {
  if (message.sender === 'user') return 'idle';

  const text = (message.text || '').toLowerCase();

  // Approval required or pending mutation
  if (
    message.isApprovalPrompt ||
    message.technical_details?.approval_status === 'pending' ||
    text.includes('please reply with "yes"') ||
    text.includes('confirm delete')
  ) {
    return 'point';
  }

  // Mutation performed or explicit positive confirmation
  if (
    text.includes("i've completed that change") ||
    text.includes('successfully added') ||
    text.includes('successfully removed') ||
    text.includes('successfully updated') ||
    text.includes('successfully deleted') ||
    text.includes('record(s) deleted') ||
    text.includes('record(s) inserted') ||
    text.includes('record(s) updated') ||
    text.includes('done —') ||
    message.technical_details?.approval_status === 'approved'
  ) {
    return 'thumbs_up';
  }

  // Error or execution problem
  if (
    text.startsWith('**error:**') ||
    text.includes('error:') ||
    text.includes('encountered an error') ||
    Boolean(message.technical_details?.error)
  ) {
    return 'confused';
  }

  // Data insights / tabular results / KPI breakdown
  if (
    message.technical_details?.execution_result?.rows &&
    message.technical_details.execution_result.rows.length > 0
  ) {
    return 'idea';
  }

  // Analysis / overview / briefing
  if (text.includes('executive briefing') || text.includes('key takeaway') || text.includes('overview')) {
    return 'happy';
  }

  return 'talking';
}

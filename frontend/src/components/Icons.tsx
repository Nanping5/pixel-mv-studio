import React from "react";

interface IconProps {
  size?: number;
}

export const ArrowRightIcon: React.FC<IconProps> = ({ size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.8" strokeLinecap="square" aria-hidden="true">
    <path d="M4 12H19" />
    <path d="M13 6L19 12L13 18" />
  </svg>
);

export const ArrowLeftIcon: React.FC<IconProps> = ({ size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.8" strokeLinecap="square" aria-hidden="true">
    <path d="M20 12H5" />
    <path d="M11 6L5 12L11 18" />
  </svg>
);

export const UploadIcon: React.FC<IconProps> = ({ size = 28 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="square" aria-hidden="true">
    <path d="M12 16V4" />
    <path d="M6 10L12 4L18 10" />
    <path d="M4 20H20" />
  </svg>
);

export const LyricsIcon: React.FC<IconProps> = ({ size = 28 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="square" aria-hidden="true">
    <path d="M4 6H20" />
    <path d="M4 12H16" />
    <path d="M4 18H12" />
  </svg>
);

export const DownloadIcon: React.FC<IconProps> = ({ size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.8" strokeLinecap="square" aria-hidden="true">
    <path d="M12 4V16" />
    <path d="M6 10L12 16L18 10" />
    <path d="M4 20H20" />
  </svg>
);

export const HistoryIcon: React.FC<IconProps> = ({ size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="square" aria-hidden="true">
    <rect x="3" y="4" width="18" height="16" />
    <path d="M8 9H16" />
    <path d="M8 14H13" />
  </svg>
);

export const CloseIcon: React.FC<IconProps> = ({ size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.8" strokeLinecap="square" aria-hidden="true">
    <path d="M5 5L19 19" />
    <path d="M19 5L5 19" />
  </svg>
);

export const SearchIcon: React.FC<IconProps> = ({ size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="square" aria-hidden="true">
    <circle cx="11" cy="11" r="7" />
    <path d="M16.5 16.5L21 21" />
  </svg>
);

export const EditIcon: React.FC<IconProps> = ({ size = 16 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="square" aria-hidden="true">
    <path d="M4 20H8L19 9L15 5L4 16V20Z" />
  </svg>
);

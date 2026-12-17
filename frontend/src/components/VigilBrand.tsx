import React from "react";

export const VigilLogoMark: React.FC<{ size?: number }> = ({ size = 36 }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 40 40"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    aria-hidden="true"
  >
    <defs>
      <linearGradient id="vigilGrad" x1="4" y1="4" x2="36" y2="36" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#C66A32" />
        <stop offset="100%" stopColor="#75452F" />
      </linearGradient>
    </defs>
    <rect x="2" y="2" width="36" height="36" rx="11" fill="url(#vigilGrad)" />
    <path
      d="M9.5 20C12.2 14.8 16.1 12.2 20 12.2C23.9 12.2 27.8 14.8 30.5 20C27.8 25.2 23.9 27.8 20 27.8C16.1 27.8 12.2 25.2 9.5 20Z"
      stroke="#F8F3ED"
      strokeWidth="2.1"
      strokeLinejoin="round"
    />
    <circle cx="20" cy="20" r="4.2" fill="#E9A36B" />
    <circle cx="20" cy="20" r="1.9" fill="#29221E" />
  </svg>
);

export const VigilWordmark: React.FC<{ compact?: boolean }> = ({ compact = false }) => (
  <div className="flex items-center gap-2.5 select-none">
    <VigilLogoMark size={36} />
    {!compact && (
      <div className="leading-tight">
        <div className="text-base font-extrabold tracking-[0.14em] text-[#75452F] dark:text-[#E9A36B]">
          VIGIL
        </div>
        <div className="text-[11px] font-medium text-[#8B7B70] dark:text-[#B8A699]">
          Your Strategy. Under Watch.
        </div>
      </div>
    )}
  </div>
);


export function BrandMark({ className = 'h-7 w-7' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <rect width="32" height="32" rx="8" fill="#0F172A" />
      <path
        d="M9.5 11.5L16 8L22.5 11.5V20.5L16 24L9.5 20.5V11.5Z"
        stroke="#FFFFFF"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      <path d="M9.5 11.5L16 15L22.5 11.5" stroke="#FFFFFF" strokeWidth="1.4" strokeLinejoin="round" />
      <path d="M16 15V24" stroke="#FFFFFF" strokeWidth="1.4" />
      <circle cx="22.5" cy="10" r="3" fill="#10B981" stroke="#0F172A" strokeWidth="1.5" />
    </svg>
  )
}

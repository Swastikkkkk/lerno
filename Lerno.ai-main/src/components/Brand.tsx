/** Xplainr brand: an "x" over an arrow that ends in a play button (text in, video out). */
export function LogoMark({ size = 28, className = "" }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" className={className} aria-hidden>
      <rect width="64" height="64" rx="15" fill="#0a0a0a" />
      <rect x="0.75" y="0.75" width="62.5" height="62.5" rx="14.25" fill="none" stroke="#fff" strokeOpacity=".14" strokeWidth="1.5" />
      <path d="M23.5 13.5 L40.5 32.5 M40.5 13.5 L23.5 32.5" stroke="#fff" strokeWidth="5.6" strokeLinecap="round" />
      <path d="M14 41 C 22 50.5, 35 51.5, 43.5 45.5" fill="none" stroke="#fff" strokeWidth="4.4" strokeLinecap="round" />
      <path d="M41.2 38.6 L52.5 42.4 L45.2 51.6 Z" fill="#fff" stroke="#fff" strokeWidth="2.4" strokeLinejoin="round" />
    </svg>
  );
}

/** "xplainr" with an arrow from the x to the r that ends in a play head. Scales with font size. */
export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span className={`relative inline-block pb-[0.36em] font-bold leading-none tracking-[-0.045em] text-white ${className}`} aria-label="Xplainr">
      xplainr
      <svg viewBox="0 0 300 44" fill="none" aria-hidden className="absolute bottom-0 left-[0.03em] h-[0.44em] w-[3em]">
        <path d="M5 9 C 80 40, 190 42, 262 22" stroke="currentColor" strokeWidth="7" strokeLinecap="round" />
        <path d="M255 9 L292 14 L266 40 Z" fill="currentColor" stroke="currentColor" strokeWidth="5" strokeLinejoin="round" />
      </svg>
    </span>
  );
}

export default function Brand({ size = 28, className = "", textClass = "text-[19px]" }: { size?: number; className?: string; textClass?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 ${className}`}>
      <LogoMark size={size} />
      <Wordmark className={textClass} />
    </span>
  );
}

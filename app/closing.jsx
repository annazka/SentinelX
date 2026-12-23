"use client";

import { useEffect, useRef } from "react";
import AsciiX from "./ascii-x";

// The two halves of the X meet as the page reaches its end.
export default function Closing() {
  const spread = useRef(0), box = useRef(null);

  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const measure = () => {
      const { top, height, width } = box.current.getBoundingClientRect();
      const done = Math.min(1, Math.max(0, (innerHeight - top) / height));
      spread.current = (1 - done) ** 2 * (width / height) * 1.6;
    };
    measure();
    addEventListener("scroll", measure, { passive: true });
    addEventListener("resize", measure);
    return () => { removeEventListener("scroll", measure); removeEventListener("resize", measure); };
  }, []);

  return <div className="closing" ref={box}><AsciiX spread={spread} size={0.42} /></div>;
}

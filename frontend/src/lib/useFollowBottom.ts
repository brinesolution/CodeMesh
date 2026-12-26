import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

const NEAR_BOTTOM_PX = 96;

export function useFollowBottom(resetKey: unknown) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLElement>(null);
  const following = useRef(true);
  const lastTop = useRef(0);
  const [awayFromBottom, setAwayFromBottom] = useState(false);

  const stick = useCallback(() => {
    const scroller = scrollRef.current;
    if (!scroller || !following.current) return;
    scroller.scrollTop = scroller.scrollHeight;
    lastTop.current = scroller.scrollTop;
    setAwayFromBottom(false);
  }, []);

  const onScroll = useCallback(() => {
    const scroller = scrollRef.current;
    if (!scroller) return;
    const distance = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight;
    if (scroller.scrollTop < lastTop.current && distance > 2) following.current = false;
    else if (distance <= NEAR_BOTTOM_PX) following.current = true;
    lastTop.current = scroller.scrollTop;
    setAwayFromBottom(!following.current && distance > NEAR_BOTTOM_PX);
  }, []);

  const follow = useCallback(() => { following.current = true; stick(); }, [stick]);
  const release = useCallback(() => { following.current = false; }, []);

  useLayoutEffect(() => { follow(); }, [follow, resetKey]);

  useEffect(() => {
    const observer = new ResizeObserver(stick);
    if (contentRef.current) observer.observe(contentRef.current);
    if (scrollRef.current) observer.observe(scrollRef.current);
    return () => observer.disconnect();
  }, [stick]);

  return { scrollRef, contentRef, onScroll, awayFromBottom, follow, release, stick };
}

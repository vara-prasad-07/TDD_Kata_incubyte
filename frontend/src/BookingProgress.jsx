import { useLayoutEffect, useRef, useState, useEffect } from "react";

export function BookingProgress({
  onFinish,
  cancellation = false,
  pendingText,
}) {
  const message =
    pendingText ??
    (cancellation
      ? onFinish
        ? "Booking cancelled"
        : "Cancelling your booking…"
      : onFinish
        ? "Payment successful!"
        : "Confirming your booking…");
  const modal = useRef(null);
  const [loaded, setLoaded] = useState(false);
  useLayoutEffect(() => {
    const dialog = modal.current;
    dialog.showModal?.();
    return () => dialog.close?.();
  }, []);
  useEffect(() => {
    if (!onFinish) return;
    // Release the receipt even if the image stalls or CSS animations are disabled.
    const timeout = setTimeout(onFinish, loaded ? 3300 : 2000);
    return () => clearTimeout(timeout);
  }, [onFinish, loaded]);
  return (
    <dialog
      ref={modal}
      className="bookingProgress"
      aria-label={cancellation ? "Cancellation progress" : "Booking progress"}
      onCancel={(e) => e.preventDefault()}
    >
      <div
        className={loaded ? "progressInner ticketReady" : "progressInner"}
        onAnimationEnd={(e) => {
          if (e.target === e.currentTarget && loaded) onFinish();
        }}
      >
        {onFinish ? (
          <img
            src={cancellation ? "/ticket-cancelled.svg" : "/ticket-success.svg"}
            alt={cancellation ? "Ticket cancelled" : "Booking successful"}
            width={420}
            className="ticketAnimation"
            onLoad={() => setLoaded(true)}
            onError={onFinish}
          />
        ) : (
          <span className="progressRing" aria-hidden="true" />
        )}
        <div role="status">{message}</div>
      </div>
    </dialog>
  );
}

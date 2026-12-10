import { useEffect, useRef } from 'react';

export default function Dialog({ id, className, label, labelledBy, onClose, children }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    const previouslyFocused = document.activeElement;
    dialog.showModal();
    return () => {
      dialog.close();
      if (previouslyFocused?.isConnected) previouslyFocused.focus();
    };
  }, []);
  function backdropClick(event) {
    const rect = event.currentTarget.getBoundingClientRect();
    if (event.target === event.currentTarget && (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom)) onClose();
  }
  return <dialog ref={ref} id={id} className={className} aria-label={label} aria-labelledby={labelledBy}
    onCancel={event => { event.preventDefault(); onClose(); }} onClick={backdropClick}>
    <button className="close" type="button" data-close aria-label={`Close ${label || 'dialog'}`} onClick={onClose}>×</button>
    {children}
  </dialog>;
}

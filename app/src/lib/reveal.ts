/** A form that opens near the edge is brought into view, on the phone above the menu and the keyboard. */
export const reveal = (box: HTMLElement) => { requestAnimationFrame(() => box.scrollIntoView({ block: 'nearest' })); };

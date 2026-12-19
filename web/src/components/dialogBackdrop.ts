import type { MouseEvent } from "react"

export function isBackdropClick(event: MouseEvent<HTMLDialogElement>) {
  if (event.target !== event.currentTarget) return false
  const box = event.currentTarget.getBoundingClientRect()
  return event.clientX < box.left || event.clientX >= box.right ||
    event.clientY < box.top || event.clientY >= box.bottom
}

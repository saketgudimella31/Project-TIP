import * as React from 'react'
import * as DialogPrimitive from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import { cn } from '@/lib/utils'
import { Button } from './button'

const Dialog = DialogPrimitive.Root
const DialogClose = DialogPrimitive.Close

const DialogContent = React.forwardRef<
  React.ComponentRef<typeof DialogPrimitive.Content>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Content>
>(
  ({ className, children, ...props }, ref) => {
    return (
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/50" />
        <DialogPrimitive.Content
          ref={ref}
          className={cn(
            'fixed inset-x-4 top-1/2 z-50 mx-auto max-h-[90vh] max-w-xl -translate-y-1/2 overflow-y-auto rounded-lg border bg-background p-6 shadow-lg',
            className,
          )}
          {...props}
        >
          {children}
          <DialogPrimitive.Close className="absolute right-4 top-4 rounded p-1 text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
            aria-label="Close dialog">
            <X className="h-5 w-5" aria-hidden="true" />
          </DialogPrimitive.Close>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    )
  }
)
DialogContent.displayName = 'DialogContent'

interface DialogHeaderProps extends React.HTMLAttributes<HTMLDivElement> {
  children: React.ReactNode
}

const DialogHeader = ({ className, children, ...props }: DialogHeaderProps) => {
  return (
    <div className={cn('mb-4', className)} {...props}>
      {children}
    </div>
  )
}

const DialogTitle = ({ className, children, ...props }: React.ComponentPropsWithoutRef<typeof DialogPrimitive.Title>) => {
  return (
    <DialogPrimitive.Title
      className={cn('pr-8 text-xl font-semibold', className)}
      {...props}
    >
      {children}
    </DialogPrimitive.Title>
  )
}

const DialogDescription = ({ className, children, ...props }: React.ComponentPropsWithoutRef<typeof DialogPrimitive.Description>) => {
  return (
    <DialogPrimitive.Description
      className={cn('text-sm text-muted-foreground', className)}
      {...props}
    >
      {children}
    </DialogPrimitive.Description>
  )
}

const ConfirmationDialog = ({ open, onOpenChange, title, description, descriptionClassName, confirmLabel, onConfirm }: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description: string
  descriptionClassName?: string
  confirmLabel: string
  onConfirm: React.MouseEventHandler<HTMLButtonElement>
}) => {
  const cancelButton = React.useRef<HTMLButtonElement>(null)
  const returnFocus = React.useRef<HTMLElement | null>(null)

  return <Dialog open={open} onOpenChange={onOpenChange}>
    <DialogContent
      onOpenAutoFocus={(event) => {
        event.preventDefault()
        returnFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
        cancelButton.current?.focus()
      }}
      onCloseAutoFocus={(event) => {
        event.preventDefault()
        returnFocus.current?.focus()
      }}
      onPointerDownOutside={(event) => event.preventDefault()}
    >
      <DialogHeader>
        <DialogTitle>{title}</DialogTitle>
        <DialogDescription className={cn('mt-3', descriptionClassName)}>{description}</DialogDescription>
      </DialogHeader>
      <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
        <Button ref={cancelButton} type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button type="button" onClick={(event) => { onOpenChange(false); onConfirm(event) }}>{confirmLabel}</Button>
      </div>
    </DialogContent>
  </Dialog>
}

export { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogClose, ConfirmationDialog }

import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import type { Shot } from '../shot'

const pictureIn = (data: DataTransfer | null) => [...(data?.files ?? [])].find((f) => f.type.startsWith('image/'))

/** Reads a picture that was dropped or pasted anywhere on the page, or chosen as a file. */
export const Screenshot = ({ onRead, message, text, children }: { onRead: (shot: Shot) => void; message: ReactNode; text: string; children?: ReactNode }) => {
  const box = useRef<HTMLDivElement>(null)
  const [over, setOver] = useState(false)
  const [state, setState] = useState<'idle' | 'reading' | 'failed'>('idle')
  const read = useCallback(async (picture: Blob) => {
    setState('reading')
    box.current?.scrollIntoView({ block: 'nearest' })
    try {
      const [{ readWords }, { readShot }] = await Promise.all([import('../ocr'), import('../shot')])
      onRead(readShot(await readWords(picture)))
      setState('idle')
    } catch {
      setState('failed')
    }
  }, [onRead])
  useEffect(() => {
    const paste = (event: ClipboardEvent) => {
      const picture = pictureIn(event.clipboardData)
      if (!picture) return
      event.preventDefault()
      void read(picture)
    }
    const drag = (event: DragEvent) => {
      if (!event.dataTransfer?.types.includes('Files')) return
      event.preventDefault() // otherwise the browser leaves the site and opens the picture
      if (event.type === 'dragover') return setOver(true)
      setOver(false)
      const picture = pictureIn(event.dataTransfer)
      if (picture) void read(picture)
      else setState('failed')
    }
    const leave = (event: DragEvent) => { if (!event.relatedTarget) setOver(false) }
    document.addEventListener('paste', paste)
    document.addEventListener('dragover', drag)
    document.addEventListener('drop', drag)
    document.addEventListener('dragleave', leave)
    return () => {
      document.removeEventListener('paste', paste)
      document.removeEventListener('dragover', drag)
      document.removeEventListener('drop', drag)
      document.removeEventListener('dragleave', leave)
    }
  }, [read])
  return (
    <div ref={box} className={`shot${over ? ' over' : ''}`}>
      <p><b>{over ? 'Drop the picture now.' : 'Drag a screenshot from TWS to this window, or paste it with Ctrl+V.'}</b> {text} The picture is read inside your browser and not sent anywhere.</p>
      <label className="button plain">Choose a Picture
        <input type="file" accept="image/*" onChange={(e) => {
          const picture = e.target.files?.[0]
          if (picture) void read(picture)
          e.target.value = ''
        }} />
      </label>
      <p role="status">{state === 'reading' ? 'Reading the picture. The first time takes a little longer.' : state === 'failed' ? <span className="down">The picture could not be read. Try again.</span> : message}</p>
      {children}
    </div>
  )
}

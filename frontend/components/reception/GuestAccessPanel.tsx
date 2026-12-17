import { useState } from "react";

import { Badge, Button, Card } from "@/components/ui/primitives";

export interface IssuedCredential {
  credential: string;
  expires_at: string;
  access_url: string;
}

export interface RoomQr {
  access_url: string;
  svg: string;
}

interface GuestAccessProps {
  room: string;
  timeZone?: string;
  qr?: RoomQr;
  credential?: IssuedCredential;
  busy: boolean;
  error?: string;
  onIssue: () => void;
  onLoadQr: () => void;
  onClose: () => void;
}

export function GuestAccessPanel({ room, timeZone, qr, credential, busy, error, onIssue, onLoadQr, onClose }: GuestAccessProps) {
  const [notice, setNotice] = useState("");
  const qrImage = qr ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(qr.svg)}` : undefined;
  const portalUrl = qr?.access_url ?? credential?.access_url;
  const expires = credential ? new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium", timeStyle: "short", timeZone,
  }).format(new Date(credential.expires_at)) : null;

  async function copyLink() {
    if (!portalUrl) return;
    try {
      await navigator.clipboard.writeText(portalUrl);
      setNotice("Guest portal link copied.");
    } catch {
      setNotice("Copy the link from the portal address below.");
    }
  }

  return (
    <Card className="border-forest/20 bg-forest-soft p-4 sm:p-5" aria-label="Guest access">
      <div className="flex items-start justify-between gap-3">
        <div>
          <Badge variant="success">Checked in</Badge>
          <h2 className="mt-2 text-lg font-semibold text-forest">Guest access · Room {room}</h2>
          <p className="mt-1 text-sm text-ink-muted">Ask the guest to scan the room QR and give them the one-time code separately.</p>
        </div>
        <Button type="button" size="sm" variant="secondary" onClick={onClose}>Close</Button>
      </div>
      <div className="mt-4 flex flex-wrap items-start gap-5">
        <div className="grid justify-items-start gap-2">
          {qrImage ? (
            <>
              {/* The server returns a room-only QR, with no credential in the link. */}
              <img src={qrImage} alt={`QR code for room ${room}`} className="size-32 rounded-control border border-forest/15 bg-white p-2" />
              <a href={qrImage} download={`room-${room}-qr.svg`} className="text-sm font-semibold text-forest underline underline-offset-4">Download room QR</a>
            </>
          ) : <Button type="button" size="sm" variant="secondary" disabled={busy} onClick={onLoadQr}>Load room QR</Button>}
        </div>
        <div className="min-w-0 flex-1 space-y-2">
          {credential && (
            <>
              <p className="text-xs font-semibold text-ink-muted">One-time guest access code</p>
              <code className="block break-all rounded-control bg-white p-2 text-sm font-semibold text-forest">{credential.credential}</code>
              <p className="text-xs text-ink-muted">Expires <time dateTime={credential.expires_at}>{expires}</time>{timeZone ? " (hotel time)" : ""}.</p>
            </>
          )}
          <div className="flex flex-wrap gap-2">
            {portalUrl && <Button type="button" size="sm" variant="secondary" onClick={copyLink}>Copy guest portal link</Button>}
            <Button type="button" size="sm" disabled={busy} onClick={onIssue}>{credential ? "Reissue access code" : "Issue access code"}</Button>
          </div>
          {portalUrl && <a href={portalUrl} className="block break-all text-xs text-forest underline">{portalUrl}</a>}
          <p className="text-xs text-ink-muted">Reissuing replaces unused codes. Existing signed-in guest sessions last until checkout or expiry.</p>
          {(busy || notice) && <p role="status" className="text-xs text-forest">{busy ? "Preparing guest access…" : notice}</p>}
          {error && <p role="alert" className="text-sm text-[#773631]">{error}</p>}
        </div>
      </div>
    </Card>
  );
}

import { safeHref } from "@/lib/utils";
import { AlertTriangle, ExternalLink } from "lucide-react";
import type { PackageCardData } from "@/lib/types";
import {
  AccommodationViewButton,
  accommodationLabel,
  accommodationWarnings,
} from "@/components/AccommodationViewButton";

const PROVIDER_LABEL: Record<string, string> = {
  lastminute: "lastminute.com",
  kiwi: "Kiwi.com",
  fli: "Google Flights",
  trivago: "trivago",
};

function providerLine(data: PackageCardData, accommodation: string): string {
  const flight = data.flight_provider ? PROVIDER_LABEL[data.flight_provider] ?? data.flight_provider : "";
  let stay = data.hotel_provider ? PROVIDER_LABEL[data.hotel_provider] ?? data.hotel_provider : "";
  if (stay && data.hotel_advertiser) stay += ` (${data.hotel_advertiser})`;
  if (flight && flight === stay) return `Fonte: ${flight}`;
  const parts = [flight ? `volo ${flight}` : "", stay ? `${accommodation.toLowerCase()} ${stay}` : ""].filter(Boolean);
  return parts.length ? `Fonti: ${parts.join(" · ")}` : "";
}

function weatherLine(w: NonNullable<PackageCardData["weather"]>): string {
  const rain = w.rain_days === 0 ? "senza pioggia" : `${w.rain_days} ${w.rain_days === 1 ? "giorno" : "giorni"} di pioggia`;
  const when = w.kind === "forecast" ? "Meteo previsto" : "Meteo nelle stesse date dell'anno scorso";
  return `${when}: ${w.t_min}–${w.t_max} °C, ${rain}`;
}

const BADGE_LABEL: Record<string, string> = {
  best_value: "Miglior valore",
  cheapest: "Più economico",
  upgrade: "Upgrade",
};

function isRemote(url?: string | null): url is string {
  return !!url && /^https?:\/\//.test(url);
}

function formatDay(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString("it-IT", { day: "2-digit", month: "short" });
}

export function formatDateRange(from?: string | null, to?: string | null): string {
  const a = formatDay(from);
  const b = formatDay(to);
  if (a && b) return `${a} – ${b}`;
  return a || b;
}

/**
 * Detail of the selected offer, opened inside its departures-board row: photo (only the
 * provider's own photo, never a stock image), facts, the agent's reason and the booking actions.
 */
export function PackageCard({ data }: { data: PackageCardData }) {
  const price = Math.round(data.price_per_person).toLocaleString("it-IT");
  const total = Math.round(data.price_total).toLocaleString("it-IT");
  const currency = data.currency === "EUR" ? "€" : data.currency;
  const remote = isRemote(data.image_url);
  const dateRange = formatDateRange(data.date_from, data.date_to);
  const accommodation = accommodationLabel(data);
  const warnings = accommodationWarnings(data);
  const flightLine = [data.departure_iata ? `da ${data.departure_iata}` : "", data.flight_summary || ""]
    .filter(Boolean)
    .join(" · ");

  // Separate cards: the headline price is a flight+hotel estimate with no single
  // combined checkout, so offer two real booking actions (hotel + flight) that each
  // match their own sub-price. Fall back to one CTA when neither sub-link is present.
  const isSeparate = data.kind === "separate";
  // Single-service cards: hide the row of the service that was not searched, and label
  // the price scope so a flight-only price is never mistaken for a full trip price.
  const isHotelOnly = data.kind === "hotel_only";
  const isFlightOnly = data.kind === "flight_only";
  const priceScope = isSeparate
    ? ` · stima volo + ${accommodation.toLowerCase()}`
    : isHotelOnly
      ? ` · solo ${accommodation.toLowerCase()}`
      : isFlightOnly
        ? " · solo volo"
        : "";
  const hotelHref = safeHref(data.hotel_url, data.booking_url);
  const flightHref = safeHref(data.flight_url);
  const hasDualCtas = isSeparate && !!(safeHref(data.hotel_url) || safeHref(data.flight_url));
  const bookingHref = safeHref(data.booking_url);
  const showBreakdown =
    isSeparate &&
    typeof data.flight_pp === "number" &&
    typeof data.hotel_pp === "number";
  const primary = "inline-flex min-h-11 items-center justify-center gap-2 rounded-[3px] bg-sign px-5 text-sm font-bold text-primary transition-colors hover:bg-sign-hover";
  const secondary = "inline-flex min-h-11 items-center justify-center gap-2 rounded-[3px] px-4 text-sm font-semibold text-flap-text ring-1 ring-inset ring-white/25 transition-colors hover:bg-white/5";
  const unavailable = "inline-flex min-h-11 items-center justify-center rounded-[3px] px-4 text-sm text-board-muted ring-1 ring-inset ring-white/10";

  return (
    <div className="grid gap-5 text-flap-text md:grid-cols-[minmax(10rem,16rem)_minmax(0,1fr)_auto]">
      {remote ? (
        // The offer's own photo: an arbitrary remote URL, so render directly (no
        // next/image optimizer/remote-pattern config, no open-proxy surface).
        // eslint-disable-next-line @next/next/no-img-element
        <img src={data.image_url as string} alt={data.destination}
          className="aspect-[16/10] w-full rounded-[2px] object-cover" />
      ) : null}
      <div className={"flex min-w-0 flex-col gap-1.5" + (remote ? "" : " md:col-span-2")}>
        {data.badge && <span className="text-xs font-semibold text-sign">{BADGE_LABEL[data.badge]}</span>}
        <h3 className="min-w-0 break-words text-lg font-bold leading-6 text-white">{data.destination}</h3>
        {!isFlightOnly && (
          <p className="min-w-0 text-sm text-board-muted">
            <span className="break-words">
              {data.hotel_name || (accommodation === "Casa" ? "Casa selezionata" : "Hotel selezionato")}
              {data.hotel_stars ? ` · ${data.hotel_stars} stelle` : ""}
              {data.hotel_rating ? ` · ${data.hotel_rating}` : ""}
            </span>
          </p>
        )}
        {!isHotelOnly && (
          <p className="min-w-0 text-sm text-board-muted">
            <span className="break-words">{flightLine || (isFlightOnly ? "Volo" : "Volo incluso")}</span>
          </p>
        )}
        <p className="text-sm text-board-muted">
          {isFlightOnly ? "Andata e ritorno" : `${data.nights} notti`}
          {dateRange ? ` · ${dateRange}` : ""}
        </p>
        {providerLine(data, accommodation) ? (
          <p className="text-xs text-board-muted">{providerLine(data, accommodation)}</p>
        ) : null}
        {data.weather ? <p className="text-sm text-board-muted">{weatherLine(data.weather)}</p> : null}
        {data.car_rental && safeHref(data.car_rental.url) ? (
          <p className="text-sm text-board-muted">
            Auto a noleggio da {Math.round(data.car_rental.price_total)} € in totale
            {data.car_rental.name ? ` (${[data.car_rental.name, data.car_rental.vendor].filter(Boolean).join(", ")})` : ""}
            {" · "}
            <a href={safeHref(data.car_rental.url)} target="_blank" rel="sponsored noopener noreferrer"
              className="underline underline-offset-2 hover:text-white">
              Vedi l&apos;auto su OctoTrip (link affiliato)
            </a>
          </p>
        ) : null}
        {warnings.length > 0 ? (
          <ul className="mt-1 flex flex-col gap-1 text-sm text-sign">
            {warnings.map((w) => (
              <li key={w} className="flex items-start gap-1.5">
                <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
                <span className="break-words">{w}</span>
              </li>
            ))}
          </ul>
        ) : null}
        {data.reason ? <p className="mt-2 max-w-[60ch] break-words text-sm leading-6 text-[#d3d6d9]">{data.reason}</p> : null}
      </div>
      <div className="flex flex-col gap-3 md:items-end">
        <div className="md:text-right">
          <div className="text-2xl font-bold leading-none text-white">{price} {currency}</div>
          <div className="mt-1 text-xs text-board-muted">a persona{priceScope}</div>
          {showBreakdown ? (
            <div className="mt-1 text-xs text-board-muted">
              Volo {Math.round(data.flight_pp as number)}€ · {accommodation} {Math.round(data.hotel_pp as number)}€ a persona
            </div>
          ) : (
            <div className="mt-1 text-xs text-board-muted">{total} {currency} in totale</div>
          )}
        </div>
        <div className="flex flex-wrap gap-2 md:justify-end">
          {!isFlightOnly && <AccommodationViewButton data={data} />}
          {hasDualCtas ? (
            <>
              {flightHref ? (
                <a href={flightHref} target="_blank" rel="noopener noreferrer" className={secondary}>Prenota volo</a>
              ) : (
                <span className={unavailable}>Volo non disponibile</span>
              )}
              {hotelHref ? (
                <a href={hotelHref} target="_blank" rel="noopener noreferrer" className={primary}>
                  Prenota {accommodation.toLowerCase()}
                </a>
              ) : (
                <span className={unavailable}>Alloggio non disponibile</span>
              )}
            </>
          ) : bookingHref ? (
            <a href={bookingHref} target="_blank" rel="noopener noreferrer" className={primary}>
              {isFlightOnly ? "Prenota volo" : isHotelOnly ? `Prenota ${accommodation.toLowerCase()}` : "Vai all'offerta"}
              <ExternalLink aria-hidden="true" className="size-4" />
            </a>
          ) : (
            <span className={unavailable}>Offerta non disponibile</span>
          )}
        </div>
      </div>
    </div>
  );
}

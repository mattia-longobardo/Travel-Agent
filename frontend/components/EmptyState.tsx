import { ArrowRight, Heart, Palmtree, Waves } from "lucide-react";
import { TravelModeSelector } from "@/components/TravelModeSelector";
import type { AccommodationType, SearchMode } from "@/lib/types";

const COMBINED_EXAMPLES = [
  {
    icon: Palmtree,
    label: "Azzorre o Canarie ad agosto",
    text: "Voglio andare in un posto tipo Azzorre o Canarie, non lontano da dove mi trovo, nella seconda metà di agosto per 1 settimana, 2 persone, max 750 € a testa volo+hotel, hotel minimo 4 stelle.",
  },
  {
    icon: Heart,
    label: "Weekend romantico a settembre",
    text: "Weekend romantico a settembre entro 400 € a testa, hotel 4 stelle.",
  },
  {
    icon: Waves,
    label: "Mare 7 notti sotto 600 EUR",
    text: "Una settimana di mare ad agosto per 2, budget 600 € a persona.",
  },
];

const EXAMPLES: Record<SearchMode, typeof COMBINED_EXAMPLES> = {
  flight_hotel: COMBINED_EXAMPLES,
  hotel_only: [
    {
      icon: Palmtree,
      label: "Soggiorno al mare ad agosto",
      text: "Cerco un alloggio al mare nella seconda metà di agosto per 7 notti, 2 persone, massimo 600 € a testa.",
    },
    {
      icon: Heart,
      label: "Weekend romantico a Roma",
      text: "Cerco un alloggio a Roma per un weekend romantico a settembre, 2 persone, entro 400 € a testa.",
    },
    {
      icon: Waves,
      label: "Casa per una settimana",
      text: "Cerco una casa vicino alla spiaggia per una settimana ad agosto, 2 persone, budget 500 € a persona.",
    },
  ],
  flight_only: [
    {
      icon: Palmtree,
      label: "Volo per le Canarie",
      text: "Cerco un volo andata e ritorno per le Canarie nella seconda metà di agosto, 2 persone, massimo 300 € a testa.",
    },
    {
      icon: Heart,
      label: "Weekend a Parigi",
      text: "Cerco un volo per Parigi per un weekend a settembre, 2 persone, entro 200 € a testa.",
    },
    {
      icon: Waves,
      label: "Volo economico per il mare",
      text: "Cerco un volo economico per una destinazione di mare ad agosto, 2 persone, budget 250 € a persona.",
    },
  ],
};

const MODE_COPY: Record<SearchMode, { title: string; description: string }> = {
  hotel_only: { title: "Dove vuoi soggiornare?", description: "Scegli hotel, case vacanza o entrambi e descrivi il soggiorno." },
  flight_only: { title: "Dove vuoi volare?", description: "Indicaci partenza, date, passeggeri e budget." },
  flight_hotel: { title: "Dove vuoi andare?", description: "Descrivi date, budget e stile del viaggio." },
};

export function EmptyState({
  onPick,
  mode,
  accommodationType,
  onModeChange,
  onAccommodationTypeChange,
}: {
  onPick: (t: string) => void;
  mode: SearchMode;
  accommodationType: AccommodationType;
  onModeChange: (mode: SearchMode) => void;
  onAccommodationTypeChange: (type: AccommodationType) => void;
}) {
  const copy = MODE_COPY[mode];
  return (
    <section className="flex w-full max-w-4xl flex-col gap-7 py-4 md:py-10">
      <div className="flex flex-col gap-2">
        <h2 className="text-3xl font-bold leading-tight md:text-4xl">{copy.title}</h2>
        <p className="text-base text-muted-foreground md:text-lg">{copy.description}</p>
      </div>
      <TravelModeSelector
        mode={mode}
        accommodationType={accommodationType}
        onModeChange={onModeChange}
        onAccommodationTypeChange={onAccommodationTypeChange}
      />
      <div className="flex flex-col">
        <h3 className="pb-2 text-xs font-semibold text-muted-foreground">Prova con</h3>
        <ul className="border-t">
          {EXAMPLES[mode].map((example) => (
            <li key={example.label} className="border-b">
              <button
                type="button"
                onClick={() => onPick(example.text)}
                className="group flex w-full items-center gap-3 px-1 py-3.5 text-left transition-colors hover:bg-card"
              >
                <example.icon aria-hidden="true" className="size-4 text-muted-foreground" />
                <span className="flex-1 text-[15px] font-semibold">{example.label}</span>
                <ArrowRight aria-hidden="true" className="size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-foreground" />
              </button>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

import { Check, GitBranch } from "lucide-react";

export function Stack() {
  return (
    <div className="stack" aria-hidden="true">
      <svg viewBox="0 0 600 490" fill="none">
        <defs>
          <linearGradient id="porcelain" x2="0.9" y2="1">
            <stop stopColor="#fff" />
            <stop offset=".55" stopColor="#f8fbff" />
            <stop offset="1" stopColor="#d9e5ff" />
          </linearGradient>
          <linearGradient id="glass">
            <stop stopColor="#e5edff" />
            <stop offset=".5" stopColor="#b1c5ff" />
            <stop offset=".51" stopColor="#dce7ff" />
            <stop offset="1" stopColor="#a4baff" />
          </linearGradient>
          <linearGradient id="blue" x1=".1" y1="0" x2=".8" y2="1">
            <stop stopColor="#7096ff" />
            <stop offset=".45" stopColor="#4068ff" />
            <stop offset="1" stopColor="#1b44e4" />
          </linearGradient>
          <linearGradient id="rim">
            <stop stopColor="#4874ff" />
            <stop offset=".48" stopColor="#2147e6" />
            <stop offset=".55" stopColor="#1537bd" />
            <stop offset="1" stopColor="#0b2fba" />
          </linearGradient>
          <filter id="depth" x="-50%" y="-60%" width="200%" height="240%">
            <feDropShadow
              dx="0"
              dy="25"
              stdDeviation="17"
              floodColor="#214de8"
              floodOpacity=".24"
            />
          </filter>
          <path
            id="plate"
            d="M144 175Q127 165 144 155L280 78Q300 67 320 78L456 155Q473 165 456 175L320 252Q300 263 280 252Z"
          />
          <path
            id="edge"
            d="M135.5 165V186Q135 191 144 196L280 273Q300 284 320 273L456 196Q465 191 464.5 186V165Z"
          />
          <g id="layer" filter="url(#depth)">
            <use href="#edge" fill="url(#glass)" stroke="#92abeb" />
            <use href="#plate" fill="url(#porcelain)" stroke="#a3baff" />
            <use
              href="#plate"
              transform="translate(30 16.5) scale(.9)"
              stroke="#bdcfff"
              strokeDasharray="4 4"
            />
            <path
              d="M359 241l62-35"
              stroke="#f7fbff"
              strokeWidth="4"
              strokeLinecap="round"
            />
            <path
              d="M166 194l4 2m5 3 4 2m5 3 4 2"
              stroke="#557ffc"
              strokeWidth="4"
              strokeLinecap="round"
            />
          </g>
        </defs>
        <g stroke="#7298f9" strokeOpacity=".65">
          <path
            strokeDasharray="5 5"
            d="M15 342 563 32M21 144 550 444M24 233l435 247M109 460 590 186M152 23 575 264M20 395 586 74"
          />
          <path
            d="M17 263 175 173M389 295l137-77v-63M320 381l102 57 112-64M291 254 58 386"
            strokeWidth="1.5"
          />
          {[
            [55, 242],
            [58, 386],
            [422, 438],
            [534, 374],
            [526, 155],
            [484, 77],
            [106, 282],
          ].map(([x, y]) => (
            <g key={x}>
              <circle cx={x} cy={y} r="9" fill="#dae5ff" />
              <circle
                cx={x}
                cy={y}
                r="5"
                fill="#3963fb"
                stroke="#fff"
                strokeWidth="2"
              />
            </g>
          ))}
        </g>
        <use href="#layer" y="148" />
        <use href="#layer" y="75" />
        <g filter="url(#depth)">
          <use href="#edge" fill="url(#rim)" stroke="#2147ce" />
          <use
            href="#plate"
            fill="url(#blue)"
            stroke="#769bff"
            strokeWidth="2"
          />
          <use
            href="#plate"
            transform="translate(18 9.9) scale(.94)"
            stroke="white"
            strokeOpacity=".32"
          />
          <path
            d="M165 193l4 2m5 3 4 2m5 3 4 2"
            stroke="#a7ecff"
            strokeWidth="4"
            strokeLinecap="round"
          />
          <g
            transform="translate(300 162) matrix(1.16 .65 -1.16 .65 0 0)"
            fill="#fff"
          >
            <path d="M-48 31 0-37 48 31 0 5ZM-34 52 0 15 34 52 0 39Z" />
          </g>
        </g>
      </svg>
      <div className="float branch">
        <GitBranch size={16} />
        main
      </div>
      <div className="float shipped">
        <span className="rounded-full bg-emerald-500 p-1 text-white">
          <Check size={13} strokeWidth={3} />
        </span>
        Deployed
      </div>
    </div>
  );
}

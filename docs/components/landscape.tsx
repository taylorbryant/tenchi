/** A small landscape for the introduction. The paper is the page background. */
export function Landscape() {
  return (
    <svg className="landscape" aria-hidden="true" viewBox="0 0 300 156">
      <defs>
        <path
          id="cedar"
          d="M0 0l-2 7 1-1-3 6 2-1-4 7 3-1-4 7 4-1-5 7 6-2v5h3v-5l6 2-4-7 4 1-5-8 3 1-4-6 3 1-3-6 1 1z"
        />
        <g id="grove">
          <use href="#cedar" transform="translate(0 9) scale(.66)" />
          <use href="#cedar" x="7" />
          <use href="#cedar" transform="translate(14 14) scale(.52)" />
          <use href="#cedar" transform="translate(19 7) scale(.8)" />
          <use href="#cedar" transform="translate(25 17) scale(.45)" />
        </g>
      </defs>
      <circle cx="193" cy="45" r="21" className="fill-[#ef8862]" />
      <g className="fill-[#dce9e3] dark:fill-[#314841]">
        <path d="M13 105l20-6 8-5 12-3 14-8 15-3 19-12 10-4 11-9 6-1 17-16 7 1 10 9 5 2 7 8 9 3 10 10 15 4 10 5 13 4 28 23z" />
        <path d="M123 30h42l-8-1h-16l-3-1zM201 39h46l-16-2-21 1zM76 62h47l-12-2-13 1z" />
      </g>
      <path
        className="fill-bg"
        d="M122 62l23-24 7 1 22 21-16-10 2 6-8-6-3 9-1-16-12 14 3-7z"
      />
      <g className="fill-[#a4c4b8] dark:fill-[#44675a]">
        <path d="M2 113l25-10 15-3 8-7 11-3 14-12 7-3 24-17 14 7 10 10 14 6 21 15 13 14z" />
        <path d="M103 110l30-12 18-13 6-1 9-8 15-6 12 6 9 7 21 3 12 9 26 11z" />
        <use href="#grove" transform="translate(76 68) scale(.36)" />
        <use href="#grove" transform="translate(175 63) scale(.3)" />
      </g>
      <path
        className="fill-bg"
        d="M31 97l41-5h55l-35 3 73 4-56 1-34-2zM181 83l36-2 18 2zM1 109l37-3 32 3 23 1-18 3z"
      />
      <g className="fill-[#548f7c] dark:fill-[#6c9886]">
        <path d="M9 116l17-6 11-1 18-7 12-1 21-8 16 4 19 11 35 7zM138 113l19-6 28-20 8 3 18 11-10 12z" />
        {[32, 52, 74, 92, 110, 168, 183].map((x, i) => (
          <use
            href="#grove"
            key={x}
            transform={`translate(${x} ${[97, 85, 74, 82, 96, 78, 69][i]}) scale(${[0.43, 0.64, 0.72, 0.62, 0.4, 0.6, 0.7][i]})`}
          />
        ))}
      </g>
      <g className="fill-[#174e43] dark:fill-[#a4cfbb]">
        <path d="M147 121l19-7 18-1 12-5 6-6 18-1 18 2 17 9 13 1 9 5 16 3z" />
        <use href="#grove" transform="translate(245 74) scale(1.2)" />
        <use href="#grove" transform="translate(174 92) scale(.66)" />
        <use href="#grove" transform="translate(152 102) scale(.44)" />
        <use href="#grove" transform="translate(272 100) scale(.56)" />
        <path d="M186 54q34 7 68 0l-5 7q-29 4-58 0zM194 62h52v4h-52zM197 65l-3 43h7l2-43zM237 65l2 43h7l-3-43zM190 73h60v4h-60zM217 65h6v9h-6z" />
        <path
          d="M15 121h66l-28 2zM89 122l26-2 15 2zM166 126l39-2 67 2-58 2zM196 133l24-2 31 2zM205 138h14l-9 2z"
          opacity=".65"
        />
      </g>
      <g
        className="fill-none stroke-[#638e7d] dark:stroke-[#9ecbbc]"
        strokeLinecap="round"
      >
        <path
          d="M49 130h35m-20 6h49m-13-8h55m-27 7h11m-4 7h42m-17-10h24m-3 15h22m38-7h12m14-9h10"
          opacity=".55"
        />
        <path
          d="M72 42q5 0 7 3 1-4 6-6m2-9q4 0 6 3 1-3 5-4m-1 14q3 0 5 2 1-3 4-4"
          strokeWidth="1.4"
        />
      </g>
    </svg>
  );
}

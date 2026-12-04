import type { MultiPolygon } from "geojson";

/**
 * A coarse outline of the Japanese islands and the seas between them, used for one thing: telling a place label of Japan from a label of a neighbouring country on the
 * vector basemap (Seoul, Busan, Shanghai, Taipei, Vladivostok and the others sit outside it). It is drawn by hand, generously on the Japanese side and tight on the coast
 * of Korea, China, Taiwan and Sakhalin; it is not a boundary and claims none. It follows GSI's convention: the Northern Territories (Kunashiri, Etorofu, Shikotan, the
 * Habomai islands), Takeshima, the Senkaku islands, Okinotorishima and Minamitorishima are on the Japan side, so no label there is muted as foreign; Ulleungdo (Korean) is clearly outside. [longitude, latitude], counter-clockwise, closed.
 */
export const JAPAN_OUTLINE: MultiPolygon = {
  type: "MultiPolygon",
  coordinates: [
    // The islands and the seas between them, with a lobe south to Okinotorishima (136.1E 20.4N).
    [
      [
        [122.8, 24.0],
        [135.5, 24.0],
        [135.5, 19.8],
        [136.7, 19.8],
        [136.7, 24.0],
        [143.0, 24.0],
        [146.1, 34.0],
        [146.1, 41.0],
        [149.0, 41.0],
        [149.0, 45.9],
        [141.0, 45.9],
        [140.5, 44.0],
        [139.0, 42.0],
        [138.0, 40.0],
        [135.0, 37.5],
        [133.0, 37.5],
        [131.7, 37.5],
        [131.7, 36.7],
        [130.0, 35.35],
        [128.5, 34.8],
        [128.5, 32.5],
        [128.9, 31.0],
        [122.8, 27.0],
        [122.8, 24.0],
      ],
    ],
    // Minamitorishima (153.98E 24.29N).
    [
      [
        [153.4, 23.8],
        [154.6, 23.8],
        [154.6, 24.8],
        [153.4, 24.8],
        [153.4, 23.8],
      ],
    ],
  ],
};

/**
 * Kunashiri, Etorofu, Shikotan and the Habomai islands. The vector basemap names places there by their Russian names (Yuzhno-Kurilsk, in katakana); GSI's names, drawn in the layer above, are the
 * Japanese ones, so the basemap draws no place label of its own inside these boxes, at any zoom. The Nemuro peninsula (the city of Nemuro, 145.58E 43.33N) is outside them.
 */
export const NORTHERN_TERRITORIES: MultiPolygon = {
  type: "MultiPolygon",
  coordinates: [
    // Kunashiri, Shikotan and Etorofu.
    [
      [
        [145.2, 43.6],
        [149.0, 43.6],
        [149.0, 45.9],
        [145.2, 45.9],
        [145.2, 43.6],
      ],
    ],
    // The Habomai islands, off the Nemuro peninsula.
    [
      [
        [145.9, 43.35],
        [146.2, 43.35],
        [146.2, 43.6],
        [145.9, 43.6],
        [145.9, 43.35],
      ],
    ],
  ],
};

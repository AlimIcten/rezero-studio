export type ThemeId = 'emilia' | 'rem' | 'beatrice' | 'subaru'

export interface MatteTheme {
  id: ThemeId
  title: string
  subtitle: string
  isLight: boolean
  vars: Record<string, string>
  previewDots: [string, string, string]
}

// Matte palettes ported directly from ReZero_APKv3 EMTTheme.kt
export const THEMES: Record<ThemeId, MatteTheme> = {
  emilia: {
    id: 'emilia',
    title: 'Emilia',
    subtitle: 'Mat Lavanta & Buz',
    isLight: false,
    previewDots: ['#2E2A40', '#A698D9', '#8FB8CC'],
    vars: {
      '--bg': '#15141B',
      '--surface': '#1E1C26',
      '--surface-alt': '#282534',
      '--accent': '#A698D9',
      '--accent-soft': '#2C2640',
      '--accent-on': '#181426',
      '--accent-soft-on': '#D9D1F2',
      '--secondary': '#8FB8CC',
      '--text': '#E3E1EA',
      '--text-sub': '#ACA8BA',
      '--text-muted': '#8A869B',
      '--divider': '#2E2B3B',
      '--outline': '#4B475E',
      '--success': '#7BC49A',
      '--warning': '#D9B26F',
      '--danger': '#D97B7B',
      '--danger-bg': '#3E2226',
      '--danger-on': '#F4CACA',
    },
  },
  rem: {
    id: 'rem',
    title: 'Rem',
    subtitle: 'Mat Gece Mavisi',
    isLight: false,
    previewDots: ['#253244', '#7FAFD4', '#9CB4CC'],
    vars: {
      '--bg': '#14181F',
      '--surface': '#1C222C',
      '--surface-alt': '#252D3A',
      '--accent': '#7FAFD4',
      '--accent-soft': '#203042',
      '--accent-on': '#0E1924',
      '--accent-soft-on': '#CAE0F2',
      '--secondary': '#9CB4CC',
      '--text': '#E0E6EE',
      '--text-sub': '#A4B1C2',
      '--text-muted': '#8292A6',
      '--divider': '#2A3342',
      '--outline': '#455369',
      '--success': '#7BC49A',
      '--warning': '#D9B26F',
      '--danger': '#D97B7B',
      '--danger-bg': '#3D2228',
      '--danger-on': '#F4CACA',
    },
  },
  beatrice: {
    id: 'beatrice',
    title: 'Beatrice',
    subtitle: 'Mat Parşömen Sepya',
    isLight: true,
    previewDots: ['#DAD2C4', '#8C5A2B', '#944E63'],
    vars: {
      '--bg': '#EFEAE0',
      '--surface': '#E5DFD3',
      '--surface-alt': '#DAD2C4',
      '--accent': '#8C5A2B',
      '--accent-soft': '#DECBB5',
      '--accent-on': '#FAF6F0',
      '--accent-soft-on': '#4A2E14',
      '--secondary': '#944E63',
      '--text': '#26201B',
      '--text-sub': '#5A4E43',
      '--text-muted': '#6E6154',
      '--divider': '#D0C6B6',
      '--outline': '#A99B87',
      '--success': '#3A7A58',
      '--warning': '#9B6820',
      '--danger': '#A63A3A',
      '--danger-bg': '#E8CECE',
      '--danger-on': '#6B1E1E',
    },
  },
  subaru: {
    id: 'subaru',
    title: 'Subaru',
    subtitle: 'Mat Grafit & Kehribar',
    isLight: false,
    previewDots: ['#3A2B20', '#D99866', '#C8A66B'],
    vars: {
      '--bg': '#171619',
      '--surface': '#201E23',
      '--surface-alt': '#2A282E',
      '--accent': '#D99866',
      '--accent-soft': '#3A2B20',
      '--accent-on': '#1E1208',
      '--accent-soft-on': '#F0CEB4',
      '--secondary': '#C8A66B',
      '--text': '#E5E2DC',
      '--text-sub': '#B0ABA2',
      '--text-muted': '#8E887E',
      '--divider': '#302D35',
      '--outline': '#4E4A56',
      '--success': '#7BC49A',
      '--warning': '#D9B26F',
      '--danger': '#D97B7B',
      '--danger-bg': '#3F2325',
      '--danger-on': '#F4CACA',
    },
  },
}

export function applyTheme(themeId: ThemeId) {
  const theme = THEMES[themeId] || THEMES.emilia
  const root = document.documentElement
  Object.entries(theme.vars).forEach(([k, v]) => root.style.setProperty(k, v))
  root.dataset.theme = theme.id
  localStorage.setItem('rezero_studio_theme', theme.id)
}

export function getSavedTheme(): ThemeId {
  const saved = localStorage.getItem('rezero_studio_theme') as ThemeId | null
  return saved && saved in THEMES ? saved : 'emilia'
}

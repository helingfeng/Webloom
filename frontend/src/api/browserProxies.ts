import client from './client'
import type {
  BrowserProxy,
  BrowserProxyCreate,
  BrowserProxyUpdate,
  ProxySetting,
} from '@/types/browserProxy'

export const listBrowserProxies = () => client.get<BrowserProxy[]>('/browser-proxies')

export const createBrowserProxy = (data: BrowserProxyCreate) =>
  client.post<BrowserProxy>('/browser-proxies', data)

export const updateBrowserProxy = (id: number, data: BrowserProxyUpdate) =>
  client.put<BrowserProxy>(`/browser-proxies/${id}`, data)

export const deleteBrowserProxy = (id: number) => client.delete(`/browser-proxies/${id}`)

export const getProxySetting = () => client.get<ProxySetting>('/browser-proxies/settings')

export const updateProxySetting = (data: Partial<Pick<ProxySetting, 'enabled' | 'strategy'>>) =>
  client.put<ProxySetting>('/browser-proxies/settings', data)

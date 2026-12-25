import { describe, it, expect } from 'vitest'
import { mount, RouterLinkStub } from '@vue/test-utils'
import LoginDialog from '@/components/LoginDialog.vue'
import PrivacyPolicy from '@/views/PrivacyPolicy.vue'
import TermsOfService from '@/views/TermsOfService.vue'
import router from '@/router'

const mountPage = (view) => mount(view, { global: { stubs: { RouterLink: RouterLinkStub } } })

const mountLogin = (props = {}) =>
  mount(LoginDialog, {
    props: { visible: true, ...props },
    global: {
      stubs: {
        Dialog: { template: '<div><slot /></div>' },
        FloatLabel: { template: '<div><slot /></div>' },
        Divider: true,
        InputText: true,
        Password: true,
        Button: { props: ['label'], template: '<button type="button">{{ label }}</button>' },
      },
    },
  })

describe('terms of service and privacy policy', () => {
  it.each([
    [TermsOfService, '服務條款', '十、聯絡方式'],
    [PrivacyPolicy, '隱私權政策', '九、聯絡方式'],
  ])('shows the whole document', (view, title, lastHeading) => {
    const wrapper = mountPage(view)
    expect(wrapper.find('h1').text()).toBe(title)
    expect(wrapper.text()).toContain('最後修訂日期')
    expect(wrapper.findAll('h2').at(-1).text()).toBe(lastHeading)
    // Reachable without a login
    expect(wrapper.get('a[href^="mailto:"]').text()).toBe('csunion.nctu@gmail.com')
  })

  it('links the terms to the privacy policy', () => {
    expect(mountPage(TermsOfService).findComponent(RouterLinkStub).props('to')).toBe('/privacy')
  })

  it.each(['/terms', '/privacy'])('opens %s with and without a login', (path) => {
    const { matched, meta } = router.resolve(path)
    expect(matched).toHaveLength(1)
    expect(meta.requiresAuth).toBeUndefined()
    expect(meta.requiresGuest).toBeUndefined()
  })

  it('asks for consent in the login dialog and opens both documents in a new tab', () => {
    const wrapper = mountLogin()
    expect(wrapper.find('.login-consent').text()).toBe('登入即代表您同意服務條款與隱私權政策')
    const links = wrapper.findAll('.login-consent a')
    expect(links.map((link) => link.attributes('href'))).toEqual(['/terms', '/privacy'])
    expect(links.every((link) => link.attributes('target') === '_blank')).toBe(true)
  })

  it('offers Google only when it is configured', async () => {
    const wrapper = mountLogin()
    expect(wrapper.text()).not.toContain('Google OAuth')
    await wrapper.setProps({ googleLoginEnabled: true })
    expect(wrapper.text()).toContain('Google OAuth')
  })
})

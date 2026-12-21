"""Windows Core Audio notifications only. No stream access on a COM callback."""
from ctypes import POINTER, Structure, c_int, c_uint, c_void_p, c_wchar_p

from comtypes import COMObject, CoCreateInstance, GUID, HRESULT, IUnknown, STDMETHOD


class PropertyKey(Structure):
    _fields_ = [("fmtid", GUID), ("pid", c_uint)]


class IMMNotificationClient(IUnknown):
    _iid_ = GUID("{7991EEC9-7E89-4D85-8390-6C703CEC60C0}")
    _methods_ = [
        STDMETHOD(HRESULT, "OnDeviceStateChanged", [c_wchar_p, c_uint]),
        STDMETHOD(HRESULT, "OnDeviceAdded", [c_wchar_p]),
        STDMETHOD(HRESULT, "OnDeviceRemoved", [c_wchar_p]),
        STDMETHOD(HRESULT, "OnDefaultDeviceChanged", [c_int, c_int, c_wchar_p]),
        STDMETHOD(HRESULT, "OnPropertyValueChanged", [c_wchar_p, PropertyKey]),
    ]


class IMMDeviceEnumerator(IUnknown):
    _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    _methods_ = [
        STDMETHOD(HRESULT, "EnumAudioEndpoints", [c_int, c_uint, POINTER(c_void_p)]),
        STDMETHOD(HRESULT, "GetDefaultAudioEndpoint", [c_int, c_int, POINTER(c_void_p)]),
        STDMETHOD(HRESULT, "GetDevice", [c_wchar_p, POINTER(c_void_p)]),
        STDMETHOD(HRESULT, "RegisterEndpointNotificationCallback", [POINTER(IMMNotificationClient)]),
        STDMETHOD(HRESULT, "UnregisterEndpointNotificationCallback", [POINTER(IMMNotificationClient)]),
    ]


class Monitor(COMObject):
    _com_interfaces_ = [IMMNotificationClient]

    def __init__(self, notify):
        super().__init__()
        self.notify = notify
        self.devices = CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"),
                                        interface=IMMDeviceEnumerator)
        self.devices.RegisterEndpointNotificationCallback(self)

    def close(self):
        self.notify = lambda: None
        self.devices.UnregisterEndpointNotificationCallback(self)

    def OnDeviceStateChanged(self, this, *args):
        self.notify()
        return 0

    OnDeviceAdded = OnDeviceRemoved = OnDeviceStateChanged

    def OnDefaultDeviceChanged(self, this, flow, role, device):
        if role in (0, 1):  # console or multimedia
            self.notify()
        return 0

    def OnPropertyValueChanged(self, this, device, key):
        return 0

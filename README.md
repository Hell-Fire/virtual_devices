<div align="center">

# virtual_OCTO

**A software Aqua Computer OCTO fan controller, for testing without the real one.**

[![Licence: GPL-3.0](https://img.shields.io/badge/licence-GPL--3.0-blue)](LICENSE)
![Python: 3.11+](https://img.shields.io/badge/python-3.11%2B-informational)
![Dependencies: none (stdlib)](https://img.shields.io/badge/dependencies-none%20(stdlib)-success)

<a href="https://shop.aquacomputer.de/Monitoring-and-Controlling/QUADRO-and-OCTO/OCTO-fan-controller-for-PWM-fans::3832.html"><img src="https://shop.aquacomputer.de/images/product_images/info_images/53286.jpg" alt="The Aqua Computer OCTO: a black board with eight fan headers, four temperature sensor pins, flow, aquabus, RGBpx and USB connectors" width="420"></a>

<sub>The real OCTO. Photo: Aqua Computer GmbH &amp; Co. KG, from their shop page.</sub>

</div>

virtual_OCTO simulates the OCTO (USB `0c70:f011`, firmware 1021) in software.
A VM sees the same descriptors and reports, byte for byte, and the same control behaviour.
Coldplate needs an OCTO to test against, and the real one drives a pump.

**It belongs with [Coldplate](https://github.com/sknowledge1/Coldplate),** independent Linux fan and pump control for compatible Aqua Computer hardware.

**Safety:** serve it only to a VM, never to the host's own USB. See [Safety](docs/safety.md).

## Quick start

```sh
python3 -m virtual_octo serve --usbredir 4000 --control local/octo.sock --state local/octo-flash.json
python3 -m virtual_octo ctl --control local/octo.sock state   # in a second terminal
python3 -m unittest
```

## Documentation

- [All documentation](docs/README.md)
- [Getting started](docs/getting-started.md) and [control and faults](docs/control.md)
- [A Linux guest](docs/linux-guest.md) and [a Windows guest](docs/windows-guest.md)
- [Fidelity](docs/fidelity.md): each behaviour and its evidence
- [Contributing](CONTRIBUTING.md)

## Licence

GPL-3.0, see [LICENSE](LICENSE). Not affiliated with or endorsed by Aqua Computer.

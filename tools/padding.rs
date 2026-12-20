use enum_map::enum_map;
use maybenot::{
    Machine,
    action::Action,
    constants::STATE_END,
    dist::{Dist, DistType},
    event::Event,
    state::{State, Trans},
};
use std::{fs, io};

fn uniform(low: f64, high: f64) -> Dist {
    Dist::new(DistType::Uniform { low, high }, 0.0, high)
}

fn delay(mu: f64, sigma: f64) -> Dist {
    Dist::new(DistType::LogNormal { mu, sigma }, 0.0, 200_000.0)
}

fn padding(timeout: Dist, limit: Option<Dist>) -> Action {
    Action::SendPadding {
        bypass: false,
        replace: true,
        timeout,
        limit,
    }
}

fn prototype(budget: u64, fraction: f64, p: f64, timeout: Dist, repeat: bool) -> Machine {
    let idle = State::new(enum_map! {
        Event::TunnelSent => if repeat { vec![Trans(1, 1.0)] } else { vec![Trans(1, p as f32), Trans(0, (1.0 - p) as f32)] },
        _ => vec![],
    });
    let mut active = State::new(enum_map! {
        Event::PaddingSent => vec![Trans(usize::from(repeat), 1.0)],
        Event::TunnelSent => if repeat { vec![] } else { vec![Trans(1, 1.0)] },
        _ => vec![],
    });
    active.action = Some(padding(timeout, None));
    Machine::new(budget, fraction, 0, 0.0, vec![idle, active]).unwrap()
}

fn ripple() -> Machine {
    let start = State::new(enum_map! {
        Event::NormalSent | Event::NormalRecv => vec![Trans(1, 0.25), Trans(2, 0.5), Trans(3, 0.25)],
        _ => vec![],
    });
    let mut states = vec![start];
    for mu in [5.5, 7.5, 9.4] {
        let index = states.len();
        let mut active = State::new(enum_map! {
            Event::PaddingSent => vec![Trans(index, 1.0)],
            Event::LimitReached => vec![Trans(STATE_END, 1.0)],
            _ => vec![],
        });
        active.action = Some(padding(delay(mu, 1.0), Some(uniform(4.0, 92.0))));
        states.push(active);
    }
    Machine::new(92, 0.0, 0, 0.0, states).unwrap()
}

fn shoal(limit: u64, spacing: Option<f64>) -> Machine {
    let rates = match spacing {
        Some(d) => [(d, 1.5 * d), (1.5 * d, 3. * d), (3. * d, 6. * d)],
        None => [(150., 450.), (350., 1_250.), (900., 3_600.)],
    };
    let select = |first: usize, probability: f32| {
        let mut next = vec![
            Trans(first, probability * 0.375),
            Trans(first + 1, probability * 0.375),
            Trans(first + 2, probability * 0.25),
        ];
        if probability < 1.0 {
            next.push(Trans(STATE_END, 1.0 - probability));
        }
        next
    };
    let mut states = vec![State::new(enum_map! {
        Event::NormalSent | Event::NormalRecv => select(1, 1.0),
        _ => vec![],
    })];
    for continue_probability in [1.0, 0.75, 0.5, 0.0] {
        let next = if continue_probability == 0.0 {
            vec![Trans(STATE_END, 1.0)]
        } else {
            select(states.len() + rates.len(), continue_probability)
        };
        for (low, high) in rates {
            let index = states.len();
            let mut phase = State::new(enum_map! {
                Event::PaddingSent => vec![Trans(index, 1.0)],
                Event::NormalSent if spacing.is_some() => vec![Trans(index, 1.0)],
                Event::LimitReached => next.clone(),
                _ => vec![],
            });
            phase.action = Some(padding(
                uniform(low, high),
                Some(uniform(limit as f64 / 4., limit as f64)),
            ));
            states.push(phase);
        }
    }
    Machine::new(4 * limit, 0.0, 0, 0.0, states).unwrap()
}

fn drift(floor: f64, scale: f64, limit: u64, yield_on_send: bool) -> Machine {
    let choose = || vec![Trans(1, 0.25), Trans(2, 0.5), Trans(3, 0.25)];
    let mut states = vec![State::new(enum_map! {
        Event::NormalSent | Event::NormalRecv => choose(),
        _ => vec![],
    })];
    for median in [0.2 * scale, scale, 4.0 * scale] {
        let index = states.len();
        let mut active = State::new(enum_map! {
            Event::PaddingSent => vec![Trans(index, 1.0)],
            Event::NormalSent if yield_on_send => vec![Trans(index, 1.0)],
            Event::LimitReached => vec![Trans(STATE_END, 1.0)],
            _ => vec![],
        });
        let timeout = Dist::new(
            DistType::LogNormal {
                mu: median.ln(),
                sigma: 1.6,
            },
            floor,
            40_000.,
        );
        active.action = Some(padding(timeout, Some(uniform(12., limit as f64))));
        states.push(active);
    }
    Machine::new(limit, 0.0, 0, 0.0, states).unwrap()
}

fn write_def(name: &str, up: &Machine, down: Option<&Machine>) -> io::Result<()> {
    let client = up.serialize();
    let server = down
        .map(|m| format!("\"{}\"", m.serialize()))
        .unwrap_or_default();
    fs::write(
        format!("{name}.def"),
        format!("{name}\n{{\"client\":[\"{client}\"],\"server\":[{server}]}}\n"),
    )
}

fn main() -> io::Result<()> {
    for (name, machine) in [
        ("pad-l", prototype(150, 0.6, 0.5, delay(9.5, 1.2), false)),
        ("pad-h", prototype(400, 0.8, 0.8, delay(9.5, 1.2), false)),
        (
            "burst-l",
            prototype(150, 0.6, 0.5, uniform(1_000., 25_000.), false),
        ),
        ("padd-l", prototype(400, 0.8, 0.9, delay(8.5, 1.0), false)),
        (
            "tail-l",
            prototype(120, 0.6, 1., uniform(10_000., 30_000.), true),
        ),
    ] {
        write_def(name, &machine, None)?;
    }
    for (name, machine) in [
        ("ripple", ripple()),
        ("shoal-100", shoal(100, None)),
        ("shoal-240", shoal(240, None)),
        ("shoal-450", shoal(450, None)),
    ] {
        write_def(name, &machine, Some(&machine))?;
    }
    for (name, client_limit, client_us, server_us) in [
        ("shoal-paced", 240, 2400., 480.),
        ("shoal-gentle", 240, 4800., 960.),
        ("shoal-asym", 32, 8200., 720.),
    ] {
        let client = shoal(client_limit, Some(client_us));
        let server = shoal(240, Some(server_us));
        write_def(name, &client, Some(&server))?;
    }
    for (name, up, down) in [
        (
            "drift-a",
            drift(2600., 2400., 180, false),
            drift(340., 360., 600, false),
        ),
        (
            "drift-b",
            drift(3200., 3000., 220, true),
            drift(280., 280., 820, true),
        ),
        (
            "drift-c",
            drift(4800., 3200., 150, false),
            drift(420., 400., 780, true),
        ),
        (
            "drift-d",
            drift(5000., 1350., 160, true),
            drift(230., 230., 920, false),
        ),
        (
            "drift-e",
            drift(7000., 1800., 120, false),
            drift(600., 440., 640, false),
        ),
        (
            "drift-f",
            drift(4000., 3200., 128, true),
            drift(370., 500., 460, false),
        ),
    ] {
        write_def(name, &up, Some(&down))?;
    }
    Ok(())
}

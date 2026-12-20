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
        ("ripple", ripple()),
    ] {
        let client = format!("\"{}\"", machine.serialize());
        let server = if name == "ripple" { &client } else { "" };
        fs::write(
            format!("{name}.def"),
            format!("{name}\n{{\"client\":[{client}],\"server\":[{server}]}}\n"),
        )?;
    }
    Ok(())
}
